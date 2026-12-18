"""The free mock interview is once per person, even after the account is deleted: a one-way code of the email stays."""

import hashlib
import hmac
import threading

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from backend import models as m
from backend.eligibility import eligibility_key, normalize_for_eligibility

KEY = b"k" * 32


@pytest.mark.parametrize("raw,expected", [
    ("Alice@Example.com", "alice@example.com"),
    ("  alice@example.com ", "alice@example.com"),
    ("alice+jobs@example.com", "alice@example.com"),
    ("alice+a+b@example.com", "alice@example.com"),
    ("a.l.i.c.e@example.com", "a.l.i.c.e@example.com"),               # dots count everywhere but Gmail
    ("A.L.ice+x@GMAIL.com", "alice@gmail.com"),
    ("al.ice@googlemail.com", "alice@gmail.com"),
    ("alice+x@GoogleMail.com", "alice@gmail.com"),
    ("+tag@example.com", "+tag@example.com"),                          # nothing left of the tag: keep it whole
    ("a.b@gmail.com.au", "a.b@gmail.com.au"),                          # only the two Gmail domains
])
def test_normalisation(raw, expected):
    assert normalize_for_eligibility(raw) == expected


def test_key_is_hmac_sha256_of_the_normalised_email_under_the_eligibility_key():
    want = hmac.new(KEY, b"alice@gmail.com", hashlib.sha256).hexdigest()
    assert eligibility_key(KEY, "Al.ice+x@googlemail.com") == want
    assert eligibility_key(b"j" * 32, "alice@gmail.com") != want
    assert len(want) == 64


def test_table_holds_only_the_code_and_a_date_with_no_link_to_an_account():
    t = m.FreeMockEligibility.__table__
    assert [c.name for c in t.columns] == ["email_key", "created_at", "in_use", "give_backs"]
    assert [c.name for c in t.primary_key.columns] == ["email_key"]
    assert not t.foreign_keys


def _claim(env, h, sid="m1"):
    return env.client.post("/v1/free-mock/claim", headers=h, json={"session_id": sid})


def test_deleting_the_account_does_not_bring_the_free_mock_back(env):
    h, _ = env.sign_in("person@example.com")
    assert _claim(env, h).status_code == 200
    assert env.client.delete("/v1/account", headers=h).status_code == 204
    with env.app.state.session_factory() as db:
        assert db.execute(select(m.FreeMockClaim)).first() is None            # the claim went with the account
        row = db.execute(select(m.FreeMockEligibility)).scalar_one()          # the one-way code stayed
        assert "person" not in row.email_key and "example" not in row.email_key
    h2, _ = env.sign_in("person@example.com")
    assert env.client.get("/v1/free-mock", headers=h2).json() == {"available": False, "minutes": 15, "used": True}
    r = _claim(env, h2, "m2")
    assert r.status_code == 409 and "already used" in r.json()["error"]["message"]


def test_a_tag_or_gmail_dots_do_not_make_a_new_person(env):
    h, _ = env.sign_in("first.last@gmail.com")
    assert _claim(env, h).status_code == 200
    for other in ("firstlast+promo@googlemail.com", "FIRST.LAST@gmail.com", "f.i.r.s.t.l.a.s.t+z@gmail.com"):
        h2, _ = env.sign_in(other)
        assert _claim(env, h2, "x").status_code == 409, other
    h3, _ = env.sign_in("someone.else@gmail.com")
    assert _claim(env, h3, "y").status_code == 200


def test_a_given_back_free_mock_can_be_claimed_again_after_deletion(env):
    h, _ = env.sign_in("p@example.com")
    _claim(env, h)
    assert env.client.post("/v1/free-mock/finish", headers=h, json={"session_id": "m1", "seconds_used": 30}
                           ).json()["given_back"] is True
    with env.app.state.session_factory() as db:
        row = db.execute(select(m.FreeMockEligibility)).scalar_one()      # kept, marked free, give-back counted
        assert (row.in_use, row.give_backs) == (False, 1)
    assert _claim(env, h, "m2").status_code == 200


def test_a_released_claim_frees_the_code_only_for_its_own_account(env):
    h, a = env.sign_in("p@gmail.com")
    _claim(env, h)
    h2, b = env.sign_in("p+two@gmail.com")
    assert _claim(env, h2, "z").status_code == 409
    env.app.state.quota_store.release_free_session(b, "z")           # the loser releases: nothing of A's changes
    with env.app.state.session_factory() as db:
        assert db.execute(select(m.FreeMockEligibility)).scalar_one() is not None
        assert db.execute(select(m.FreeMockClaim.account_id)).scalar_one() == a


def test_claim_and_code_are_one_transaction(env):
    """If the code insert fails the claim must not stay behind, and the other way round."""
    h, _ = env.sign_in("p@example.com")
    with env.app.state.session_factory() as db:
        from backend.db import utcnow
        db.add(m.FreeMockEligibility(email_key=eligibility_key(env.settings.eligibility_key_bytes, "p@example.com"),
                                     created_at=utcnow()))
        db.commit()
    assert _claim(env, h).status_code == 409
    with env.app.state.session_factory() as db:
        assert db.execute(select(m.FreeMockClaim)).first() is None


def test_race_between_two_addresses_of_one_person_has_one_winner(env):
    _, a = env.sign_in("race@gmail.com")
    _, b = env.sign_in("ra.ce+2@gmail.com")
    store = env.app.state.quota_store
    results, barrier = [], threading.Barrier(2)

    def go(acct):
        barrier.wait()
        results.append(store.try_claim_free_session(acct, "s-" + acct[:4], 15))

    ts = [threading.Thread(target=go, args=(x,)) for x in (a, b)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(results) == [False, True]
    with env.app.state.session_factory() as db:
        assert len(db.execute(select(m.FreeMockClaim)).all()) == 1


def test_table_is_in_the_schema(env):
    assert "free_mock_eligibility" in inspect(env.app.state.engine).get_table_names()


def test_different_eligibility_keys_give_different_codes(env, tmp_path):
    h, _ = env.sign_in("a@example.com")
    _claim(env, h)
    with env.app.state.session_factory() as db:
        stored = db.execute(select(m.FreeMockEligibility.email_key)).scalar_one()
    assert stored == eligibility_key(env.settings.eligibility_key_bytes, "a@example.com")
    assert stored != eligibility_key(b"z" * 32, "a@example.com")


def test_status_endpoint_still_works_for_a_new_account(env):
    h, _ = env.sign_in()
    assert TestClient(env.app).get("/v1/free-mock", headers=h).json()["available"] is True

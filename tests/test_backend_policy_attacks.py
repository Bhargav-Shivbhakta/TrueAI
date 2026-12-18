"""Independent attack tests for the refund window, the refund floor, eligibility and one-checkout-at-a-time."""

import threading
from datetime import timedelta

import pytest
from sqlalchemy import select

from backend import models as m
from backend.config import ConfigError, Settings
from backend.eligibility import normalize_for_eligibility


def _lease(env, h, sid, kind="live"):
    return env.client.post("/v1/session/credentials", headers=h, json={"session_id": sid, "kind": kind})


def _passes(env):
    with env.app.state.session_factory() as db:
        return db.execute(select(m.Pass).where(m.Pass.status != "pending")
                          .order_by(m.Pass.activated_at)).scalars().all()


def _new_pass_after_expiry(env, h):
    """Pass A (already bought) ends; a while later the person buys pass B. Returns (A, B)."""
    a = _passes(env)[0]
    env.clock.now = a.expires_at + timedelta(minutes=40)
    env.buy_pass(h)
    first, second = _passes(env)
    return first, second


# ---- usage reports go to the pass their session was leased on ---------------------------------------------

def test_a_late_report_for_an_old_pass_session_is_not_booked_on_the_new_pass(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    assert _lease(env, h, "old").status_code == 200
    _a, b = _new_pass_after_expiry(env, h)
    r = env.usage(h, "old", 3600, 5.0)
    assert r.status_code == 409 and r.json()["error"]["code"] == "pass_ended"
    with env.app.state.session_factory() as db:
        assert db.execute(select(m.UsageRecord).where(m.UsageRecord.pass_id == b.id)).first() is None


def test_a_report_inside_the_old_pass_last_lease_lands_on_the_old_pass(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    a = _passes(env)[0]
    env.clock.now = a.expires_at - timedelta(seconds=30)
    assert _lease(env, h, "last").status_code == 200
    env.clock.now = a.expires_at + timedelta(seconds=10)
    env.buy_pass(h)                                     # B bought right away, while A's last lease still runs
    assert env.usage(h, "last", 600, 1.0).status_code == 200
    with env.app.state.session_factory() as db:
        rec = db.execute(select(m.UsageRecord)).scalar_one()
    assert rec.pass_id == a.id


def test_a_report_for_a_refunded_pass_session_is_refused(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    assert _lease(env, h, "s").status_code == 200
    assert env.client.post("/v1/refunds", headers=h).status_code == 200
    env.buy_pass(h)
    r = env.usage(h, "s", 600, 0.0)
    assert r.status_code == 409 and r.json()["error"]["code"] == "pass_ended"


# ---- free mock: the give-back allowance belongs to the person, not the account ----------------------------

def _claim_and_quit_early(env, email, sid):
    h, _ = env.sign_in(email)
    claimed = env.client.post("/v1/free-mock/claim", headers=h, json={"session_id": sid}).status_code
    if claimed == 200:
        assert _lease(env, h, sid, "free_mock").status_code == 200
        env.clock.advance(seconds=60)
    finish = env.client.post("/v1/free-mock/finish", headers=h, json={"session_id": sid, "seconds_used": 60})
    return h, claimed, finish.json().get("given_back")


def test_deleting_the_account_does_not_reset_the_give_back(env):
    h, claimed, given_back = _claim_and_quit_early(env, "loop@example.com", "f1")
    assert (claimed, given_back) == (200, True)
    assert env.client.delete("/v1/account", headers=h).status_code == 204
    h, claimed, given_back = _claim_and_quit_early(env, "loop@example.com", "f2")
    assert claimed == 200            # the one give-back brought it back...
    assert given_back is False       # ...but a second give-back is refused, new account or not
    assert env.client.delete("/v1/account", headers=h).status_code == 204
    _, claimed, _ = _claim_and_quit_early(env, "loop+3@example.com", "f3")
    assert claimed == 409


def test_the_eligibility_row_keeps_only_the_day(env):
    env.clock.now = env.clock.now.replace(hour=15, minute=47, second=13, microsecond=12345)
    h, _ = env.sign_in("day@example.com")
    assert env.client.post("/v1/free-mock/claim", headers=h, json={"session_id": "d"}).status_code == 200
    with env.app.state.session_factory() as db:
        row = db.execute(select(m.FreeMockEligibility)).scalar_one()
    assert (row.created_at.hour, row.created_at.minute, row.created_at.second, row.created_at.microsecond) == (
        0, 0, 0, 0)
    assert row.created_at.date() == env.clock.now.date()


def test_retaking_a_given_back_free_mock_has_one_winner(env):
    _claim_and_quit_early(env, "back@gmail.com", "m0")
    ids = [env.sign_in(e)[1] for e in ("ba.ck@gmail.com", "back+2@googlemail.com", "BACK@gmail.com")]
    store, results, barrier = env.app.state.quota_store, [], threading.Barrier(3)

    def go(acct):
        barrier.wait()
        results.append(store.try_claim_free_session(acct, "s-" + acct[:4], 15))

    ts = [threading.Thread(target=go, args=(x,)) for x in ids]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(results) == [False, False, True]


# ---- eligibility normalisation: one inbox, one code -------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ("bob@ｇｍａｉｌ.com", "bob@gmail.com"),                 # full-width letters are delivered to gmail.com
    ("ｂｏｂ@gmail.com", "bob@gmail.com"),
    ("bob@gmail.com\u200b", "bob@gmail.com"),               # zero-width space: dropped by IDNA, so same inbox
    ("b\u200bob@gmail.com", "bob@gmail.com"),
    ("bob@BÜCHER.de", "bob@xn--bcher-kva.de"),              # a Unicode domain and its xn-- form are one domain
    ("bob@xn--bcher-kva.de", "bob@xn--bcher-kva.de"),
    ('"bob"@example.com', "bob@example.com"),               # quotes around a plain local part change nothing
    ('"b.o.b+x"@gmail.com', "bob@gmail.com"),
    ("bob@gmаil.com", "bob@xn--gmil-63d.com"),               # Cyrillic a: a different, real domain; kept apart
])
def test_normalisation_folds_what_reaches_the_same_inbox(raw, expected):
    assert normalize_for_eligibility(raw) == expected


def test_a_full_width_address_is_not_a_new_person(env):
    h, _ = env.sign_in("wide@gmail.com")
    assert env.client.post("/v1/free-mock/claim", headers=h, json={"session_id": "a"}).status_code == 200
    h2, _ = env.sign_in("wide@ｇｍａｉｌ.com")
    assert env.client.post("/v1/free-mock/claim", headers=h2, json={"session_id": "b"}).status_code == 409


# ---- the terms version names the text that was shown --------------------------------------------------------

def _env_with(env, **changes):
    from fastapi.testclient import TestClient

    from backend.app import create_app
    s = env.settings.__class__(**{**env.settings.__dict__, **changes})
    app = create_app(s, stripe=env.stripe, email=env.email, minter=env.minter, clock=env.clock)
    return TestClient(app)


def test_changing_the_refund_numbers_changes_the_terms_version(env):
    default = env.client.get("/v1/passes/terms").json()
    changed = _env_with(env, refund_grace_days=3, min_ai_cost_per_hour_usd=2.0).get("/v1/passes/terms").json()
    assert changed["text"] != default["text"]
    assert changed["version"] != default["version"] and len(changed["version"]) <= 32


def test_a_checkout_with_the_version_of_other_terms_is_refused(env):
    h, _ = env.sign_in()
    default_version = env.client.get("/v1/passes/terms").json()["version"]
    other = _env_with(env, refund_grace_days=3)
    r = other.post("/v1/passes/checkout", headers=h, json={"accepted_terms_version": default_version})
    assert r.status_code == 409 and r.json()["error"]["code"] == "terms_changed"
    v = other.get("/v1/passes/terms").json()["version"]
    assert other.post("/v1/passes/checkout", headers=h, json={"accepted_terms_version": v}).status_code == 200


# ---- one checkout at a time, delayed payments included --------------------------------------------------------

def _checkout(env, h):
    v = env.client.get("/v1/passes/terms").json()["version"]
    return env.client.post("/v1/passes/checkout", headers=h, json={"accepted_terms_version": v})


def _event(env, cid, typ, status):
    return env.webhook({"id": f"evt_{typ}_{cid}", "type": typ, "data": {"object": {
        "id": cid, "payment_status": status, "payment_intent": f"pi_{cid}", "amount_total": 25000, "currency": "usd"}}})


def test_a_delayed_payment_keeps_the_lock_until_stripe_decides(env):
    h, _ = env.sign_in()
    cid = _checkout(env, h).json()["checkout_id"]
    assert _event(env, cid, "checkout.session.completed", "unpaid").json()["result"] == "processing"
    env.clock.advance(minutes=36)                    # the checkout page has lapsed, but the bank is still paying
    r = _checkout(env, h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "payment_processing"
    assert len(env.stripe.checkouts) == 1
    assert _event(env, cid, "checkout.session.async_payment_succeeded", "paid").json()["result"] == "activated"
    assert env.client.get("/v1/hours", headers=h).json()["has_pass"] is True


def test_a_failed_delayed_payment_frees_the_lock(env):
    h, _ = env.sign_in()
    cid = _checkout(env, h).json()["checkout_id"]
    _event(env, cid, "checkout.session.completed", "unpaid")
    env.clock.advance(minutes=36)
    assert _event(env, cid, "checkout.session.async_payment_failed", "unpaid").json()["result"] == "failed"
    assert _checkout(env, h).status_code == 200
    # a late success for the failed one cannot make a second pass
    assert _event(env, cid, "checkout.session.async_payment_succeeded", "paid").json()["result"] == "ignored"


def test_stripe_expires_the_page_before_the_lock_ends(env):
    from backend.config import CHECKOUT_LIFETIME_MINUTES
    h, _ = env.sign_in()
    _checkout(env, h)
    stripe_minutes = env.stripe.checkouts[0]["expires_in_minutes"]
    assert 30 <= stripe_minutes < CHECKOUT_LIFETIME_MINUTES      # Stripe's minimum is 30; a margin for clock skew


def test_the_done_page_does_not_promise_the_payment_went_through(env):
    t = env.client.get("/checkout/done").text
    assert "Payment received" not in t and "TrueAI" in t


# ---- startup checks ---------------------------------------------------------------------------------------

PROD = {"TRUEAI_SECRET_KEY": "s" * 40, "TRUEAI_ELIGIBILITY_KEY": "e" * 40,
        "TRUEAI_PUBLIC_BASE_URL": "https://api.trueai.example"}


@pytest.mark.parametrize("url", [
    "https:///checkout", "https://", "https://a b.example", "https://user:pw@api.trueai.example",
    "https://api.trueai.example/\r\nSet-Cookie: a=b", "https://api.trueai.example:99999",
    "https://api.trueai.example/x?y=1", "https://api.trueai.example/#x", "http://api.trueai.example",
])
def test_production_refuses_a_public_base_url_that_is_not_a_plain_https_address(url):
    with pytest.raises(ConfigError, match="TRUEAI_PUBLIC_BASE_URL"):
        Settings.from_env({**PROD, "TRUEAI_PUBLIC_BASE_URL": url})


@pytest.mark.parametrize("url", ["https://api.trueai.example", "https://api.trueai.example/",
                                 "https://x.example:8443/b"])
def test_production_accepts_a_plain_https_address(url):
    assert Settings.from_env({**PROD, "TRUEAI_PUBLIC_BASE_URL": url}).public_base_url == url


@pytest.mark.parametrize("days", ["99999999999", "366"])
def test_an_absurd_refund_window_is_refused_at_startup_not_at_the_first_refund(days):
    with pytest.raises(ConfigError, match="TRUEAI_REFUND_GRACE_DAYS"):
        Settings.from_env({**PROD, "TRUEAI_REFUND_GRACE_DAYS": days})


def test_production_settings_never_fall_back_to_a_derived_eligibility_key():
    with pytest.raises(ConfigError, match="TRUEAI_ELIGIBILITY_KEY"):
        _ = Settings(secret_key="s" * 40, production=True).eligibility_key_bytes


# ---- a newer pass must not hide an older pass that is still inside its refund window ----------------------

def test_an_older_pass_in_its_refund_window_can_be_refunded_while_a_newer_one_is_open(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.usage(h, "a", 3600, 10.0)
    a, b = _new_pass_after_expiry(env, h)
    q = env.client.get("/v1/refunds/quote", headers=h).json()
    assert q["pass_id"] == b.id and q["refundable_pass_ids"] == [b.id, a.id]
    qa = env.client.get(f"/v1/refunds/quote?pass_id={a.id}", headers=h).json()
    assert qa["pass_id"] == a.id and qa["refund_cents"] == 25000 - 1000
    r = env.client.post("/v1/refunds", headers=h, json={"pass_id": a.id})
    assert r.status_code == 200 and env.stripe.refunds[0]["amount_cents"] == 25000 - 1000
    assert env.client.get("/v1/hours", headers=h).json()["has_pass"] is True      # B is untouched


def test_another_accounts_pass_id_is_not_found(env):
    h, _ = env.sign_in("one@example.com")
    env.buy_pass(h)
    other = _passes(env)[0].id
    h2, _ = env.sign_in("two@example.com")
    for r in (env.client.get(f"/v1/refunds/quote?pass_id={other}", headers=h2),
              env.client.post("/v1/refunds", headers=h2, json={"pass_id": other})):
        assert r.status_code == 404 and r.json()["error"]["code"] == "no_pass"
    assert env.stripe.refunds == []


def test_post_refunds_without_a_body_still_refunds_the_newest_pass(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    assert env.client.post("/v1/refunds", headers=h).status_code == 200


# ---- refund arithmetic: checked by hand ------------------------------------------------------------------

def test_light_hour_floors_match_a_hand_calculation():
    # live: STT 2 x 60 min x $0.0077 = 0.924; Haiku 120 x (150x0.10 + 10x0.50)/1e6 = 0.0024, + 108 reads x 1500 x
    # 0.01/1e6 = 0.00162, + 12 writes x 1500 x 0.125/1e6 = 0.00225; Opus 15 x (800x4 + 250x20)/1e6 = 0.123, + 9 reads
    # x 6000 x 0.20/1e6 = 0.0108, + 6 writes x 6000 x 5/1e6 = 0.18. Sum 1.24407 -> $1.25.
    # mock: 0.462 + (0.004 + 28 x 3000 x 0.01/1e6 + 12 x 3000 x 0.125/1e6 = 0.00934) + 0.064 = 0.53534 -> $0.54.
    from mock_interview.light_hour import LightLiveHour, LightMockHour, light_live_hour_usd, light_mock_hour_usd
    assert abs(sum(LightLiveHour().breakdown_usd().values()) - 1.24407) < 1e-9
    assert abs(sum(LightMockHour().breakdown_usd().values()) - 0.53534) < 1e-9
    assert (light_live_hour_usd(), light_mock_hour_usd()) == (1.25, 0.54)


def test_ten_minutes_of_light_live_use_costs_about_a_quarter(env):
    """A person who barely used it: three leases (renewed every 4 minutes) and a 10-minute report."""
    h, _ = env.sign_in()
    env.buy_pass(h)
    for _ in range(3):
        assert _lease(env, h, "short").status_code == 200
        env.clock.advance(minutes=4)
    env.usage(h, "short", 600, 0.05)
    q = env.client.get("/v1/refunds/quote", headers=h).json()
    # 12 leased minutes x $1.25/h = $0.25 -> 25 cents; never more than the leased time at the floor rate.
    assert q["ai_cost_micro_usd"] == 250_000 and q["refund_cents"] == 25000 - 25


def test_splitting_an_hour_into_many_sessions_does_not_lower_the_cost(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    for i in range(60):
        env.usage(h, f"m{i}", 60, 0.0)
    split = env.client.get("/v1/refunds/quote", headers=h).json()["ai_cost_micro_usd"]
    assert split >= 1_250_000 - 60          # at most half a millionth of a dollar of rounding per session


def test_one_second_of_use_still_costs_at_least_a_cent(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.usage(h, "tiny", 1, 0.0)
    assert env.client.get("/v1/refunds/quote", headers=h).json()["refund_cents"] == 25000 - 1


def test_a_live_lease_reported_as_mock_keeps_the_live_floor(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    _lease(env, h, "x", "live")
    env.usage(h, "x", 3600, 0.0, kind="mock")
    q = env.client.get("/v1/refunds/quote", headers=h).json()
    assert q["breakdown"]["mock"]["seconds"] == 0 and q["ai_cost_micro_usd"] == 1_250_000


def test_two_refunds_at_once_pay_once(env):
    from fastapi.testclient import TestClient
    h, _ = env.sign_in()
    env.buy_pass(h)
    out, barrier = [], threading.Barrier(4)

    def go():
        barrier.wait()
        out.append(TestClient(env.app).post("/v1/refunds", headers=h).status_code)
    ts = [threading.Thread(target=go) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(out)[0] == 200 and out.count(200) == 1 and len(env.stripe.refunds) == 1

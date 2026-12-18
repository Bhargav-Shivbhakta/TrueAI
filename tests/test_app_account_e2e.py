"""One person's whole path through the bridge against the real backend (FastAPI in process, fake Stripe, fake email,
temporary SQLite): sign in, read the terms, check out, pay (the webhook), the pass turns active, a live session
leases keys and reports its time, the refund is quoted, and refunded. No network."""

import pytest

pytest.importorskip("fastapi")

from _bridge_helpers import Recorder, consent_and_start, error_code

from app_bridge import demo
from app_bridge.accounts import AccountService
from app_bridge.backend_client import BackendRefused
from app_bridge.engine import FakeEngine
from app_bridge.service import Bridge
from app_bridge.session_store import MemoryStore
from tests.test_app_account import in_process


def pay(env):
    """Stripe's webhook for the newest checkout, as Stripe would send it."""
    cid = env.stripe.checkouts[-1]["id"]
    r = env.webhook({"id": f"evt_{cid}", "type": "checkout.session.completed",
                     "data": {"object": {"id": cid, "payment_status": "paid", "payment_intent": f"pi_{cid}",
                                         "amount_total": 25000, "currency": "usd"}}})
    assert r.status_code == 200 and r.json()["result"] == "activated"


def test_sign_in_checkout_pass_lease_usage_refund(env, tmp_path):
    store, rec = MemoryStore(), Recorder()
    svc = AccountService.live(in_process(env.client), store)
    b = Bridge(rec, None, FakeEngine(speed=0, token_delay_s=0), tmp_path, accounts=svc)
    demo.seed(b.store, b.data)

    # signed out: the pass screen's facts are public, nothing else is
    terms = b.call("checkout.terms", {})
    assert (terms["price_usd"], terms["hours"], terms["days"]) == (250, 50, 21) and "refund" in terms["text"].lower()
    assert error_code(b, "checkout.start", {"terms_version": terms["version"]}) == "signed_out"

    # sign in with the emailed code
    env.clock.advance(minutes=2)
    b.call("auth.request_code", {"email": "Cand@Example.com"})
    assert b.call("auth.verify_code", {"email": "cand@example.com", "code": env.email.last_code("cand@example.com")}) \
        ["signed_in"]
    assert store.load().email == "cand@example.com"

    # checkout needs the terms the person saw
    with pytest.raises(BackendRefused) as e:
        b.call("checkout.start", {"terms_version": "an-old-version"})
    assert e.value.code == "terms_changed"
    started = b.call("checkout.start", {"terms_version": terms["version"]})
    assert started["checkout_url"] and started["checkout_id"] == env.stripe.checkouts[-1]["id"]
    assert b.call("checkout.status", {}) == {"active": False, "usage": {
        "has_pass": False, "hours_total": 0.0, "hours_used": 0.0, "hours_left": 0.0, "pass_ends": None}}
    sid0 = b.call("consent.prepare", {})["session_id"]
    b.call("consent.record", {"session_id": sid0, "confirmed": True})
    assert error_code(b, "live.start", {"session_id": sid0}) == "no_pass"

    # paid
    pay(env)
    st = b.call("checkout.status", {})
    assert st["active"] and st["usage"]["hours_left"] == 50 and st["usage"]["pass_ends"]
    with pytest.raises(BackendRefused) as e:
        b.call("checkout.start", {"terms_version": terms["version"]})
    assert e.value.code == "already_active"

    # a live session leases keys and reports its time when it ends
    sid = consent_and_start(b)
    out = b.call("live.stop", {})
    assert out["session_id"] == sid and out["usage_reported"] is True
    # and a longer session's time, as the engine would report it
    rep = b.backend.report_usage("live-e2e-1", "live", 3600, 3.0)
    assert rep.recorded and rep.hours.left_seconds < 50 * 3600 - 3500
    view = b.call("usage.get", {})
    assert view["usage"]["hours_used"] >= 1.0
    assert view["refund"]["paid_usd"] == 250 and 246 <= view["refund"]["refund_usd"] < 250
    quoted = view["refund"]["refund_usd"]

    # refund: what was quoted is what is paid back, and the pass ends
    r = b.call("refund.request", {})
    assert r["refund_usd"] == quoted and r["pass_ended"] is True and r["paid_usd"] == 250
    assert env.stripe.refunds[-1]["amount_cents"] == round(quoted * 100)
    assert b.call("usage.get", {})["usage"]["has_pass"] is False
    assert error_code(b, "refund.request") == "no_pass"

    # the account can now be deleted, and the token is gone from the credential store
    b.call("account.delete", {})
    assert store.load() is None and not b.call("auth.status", {})["signed_in"]
    env.clock.advance(minutes=2)
    with pytest.raises(BackendRefused) as e:
        b.call("auth.verify_code", {"email": "cand@example.com", "code": "000000"})
    assert e.value.code == "bad_code"


def test_a_pass_that_is_not_paid_yet_keeps_waiting_and_a_refund_failure_changes_nothing(env, tmp_path):
    svc = AccountService.live(in_process(env.client), MemoryStore())
    b = Bridge(Recorder(), None, FakeEngine(speed=0, token_delay_s=0), tmp_path, accounts=svc)
    env.clock.advance(minutes=2)
    b.call("auth.request_code", {"email": "w@example.com"})
    b.call("auth.verify_code", {"email": "w@example.com", "code": env.email.last_code("w@example.com")})
    b.call("checkout.start", {"terms_version": b.call("checkout.terms", {})["version"]})
    for _ in range(3):
        assert b.call("checkout.status", {})["active"] is False
    pay(env)
    env.stripe.fail_refund = True
    with pytest.raises(Exception) as e:
        b.call("refund.request", {})
    assert "didn't go through" in str(e.value)
    assert b.call("checkout.status", {})["active"] is True           # nothing was changed
    env.stripe.fail_refund = False
    assert b.call("refund.request", {})["refund_usd"] == 250.0

"""A refund can be asked for while the pass is open and for REFUND_GRACE_DAYS (7) after it ends."""

from datetime import timedelta

from sqlalchemy import select

from backend import models as m
from backend.config import REFUND_GRACE_DAYS


def _expiry(env):
    with env.app.state.session_factory() as db:
        return db.execute(select(m.Pass.expires_at)).scalar_one()


def _lease(env, h, sid="s1", kind="live"):
    return env.client.post("/v1/session/credentials", headers=h, json={"session_id": sid, "kind": kind})


def test_default_is_seven_days():
    assert REFUND_GRACE_DAYS == 7


def test_refund_works_after_expiry_inside_the_window(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.usage(h, "a", 3600, 5.0)
    env.clock.advance(days=21, hours=1)
    assert env.client.get("/v1/hours", headers=h).json()["has_pass"] is False
    q = env.client.get("/v1/refunds/quote", headers=h)
    assert q.status_code == 200 and q.json()["pass_open"] is False and q.json()["refund_cents"] == 25000 - 500
    r = env.client.post("/v1/refunds", headers=h)
    assert r.status_code == 200 and env.stripe.refunds[0]["amount_cents"] == 25000 - 500


def test_window_closes_after_the_grace_days(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    exp = _expiry(env)
    env.clock.now = exp + timedelta(days=7) - timedelta(seconds=1)
    assert env.client.get("/v1/refunds/quote", headers=h).status_code == 200
    env.clock.now = exp + timedelta(days=7)
    for r in (env.client.get("/v1/refunds/quote", headers=h), env.client.post("/v1/refunds", headers=h)):
        assert r.status_code == 409 and r.json()["error"]["code"] == "refund_window_over"
        assert "7 days" in r.json()["error"]["message"] and "ended" in r.json()["error"]["message"]
    assert env.stripe.refunds == []


def test_window_is_the_one_the_pass_was_sold_with(env):
    from backend.services.passes import Passes
    h, account_id = env.sign_in()
    env.settings = env.settings.__class__(**{**env.settings.__dict__, "refund_grace_days": 1})
    env.app.state.settings = env.settings
    env.buy_pass(h)
    env.clock.now = _expiry(env) + timedelta(days=2)
    with env.app.state.session_factory() as db:
        from backend.errors import ApiError
        try:
            Passes(db, env.settings, env.clock, env.stripe).refundable_pass(account_id)
            raise AssertionError("should be closed")
        except ApiError as e:
            assert e.code == "refund_window_over" and "1 day " in e.message


def test_quote_is_final_once_leases_and_late_reports_can_no_longer_arrive(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.usage(h, "a", 600, 1.0)
    env.clock.now = _expiry(env) - timedelta(minutes=1)
    assert env.client.get("/v1/refunds/quote", headers=h).json()["final"] is False
    env.clock.now = _expiry(env) + timedelta(seconds=env.settings.lease_seconds)
    q1 = env.client.get("/v1/refunds/quote", headers=h).json()
    assert q1["final"] is True and q1["pass_open"] is False
    env.clock.advance(days=3)
    assert env.client.get("/v1/refunds/quote", headers=h).json() == q1   # nothing moves while the window is open


def test_no_new_lease_after_expiry(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.clock.now = _expiry(env) + timedelta(seconds=1)
    assert _lease(env, h).status_code == 402


def test_a_new_session_cannot_be_reported_after_expiry(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.clock.now = _expiry(env) + timedelta(seconds=env.settings.lease_seconds + 1)
    r = env.usage(h, "late", 600, 50.0)
    assert r.status_code == 409 and r.json()["error"]["code"] == "pass_ended"
    assert env.client.get("/v1/refunds/quote", headers=h).json()["ai_cost_micro_usd"] == 0


def test_the_last_session_may_still_report_just_after_expiry(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.clock.now = _expiry(env) - timedelta(minutes=2)
    assert _lease(env, h, "last").status_code == 200
    env.clock.now = _expiry(env) + timedelta(minutes=2)
    assert env.usage(h, "last", 600, 1.0).status_code == 200


def test_refunded_pass_is_not_refundable_again_in_the_window(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.clock.advance(days=22)
    assert env.client.post("/v1/refunds", headers=h).status_code == 200
    assert env.client.post("/v1/refunds", headers=h).status_code == 404
    assert len(env.stripe.refunds) == 1


def test_account_with_no_pass_still_gets_the_plain_no_pass_answer(env):
    h, _ = env.sign_in()
    r = env.client.get("/v1/refunds/quote", headers=h)
    assert r.status_code == 404 and r.json()["error"]["code"] == "no_pass"


def test_terms_state_the_window_and_the_version_changed(env):
    t = env.client.get("/v1/passes/terms").json()
    assert "while your pass is open and for 7 days after it ends" in t["text"]
    assert t["refund_grace_days"] == 7 and t["version"] != "2026-12-17"
    h, _ = env.sign_in()
    r = env.client.post("/v1/passes/checkout", headers=h, json={"accepted_terms_version": "2026-12-17"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "terms_changed"

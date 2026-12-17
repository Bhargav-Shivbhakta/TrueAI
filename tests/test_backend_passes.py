from datetime import timedelta

from sqlalchemy import func, select

from backend import models as m
from backend.stripe_gateway import FakeStripeGateway


def test_terms_show_formula_before_payment(env):
    t = env.client.get("/v1/passes/terms").json()
    assert t["price_cents"] == 25000 and t["hours"] == 50 and t["days"] == 21
    assert "minus the AI cost" in t["text"] and "never below 0" in t["refund_formula"]


def test_checkout_needs_current_terms(env):
    h, _ = env.sign_in()
    r = env.client.post("/v1/passes/checkout", headers=h, json={"accepted_terms_version": "old"})
    assert r.status_code == 409 and "terms" in r.json()["error"]["message"]
    assert env.stripe.checkouts == []


def test_purchase_activates_for_21_days_from_activation(env):
    h, _ = env.sign_in()
    cid = env.buy_pass(h)
    assert env.stripe.checkouts[0]["amount_cents"] == 25000
    hrs = env.client.get("/v1/hours", headers=h).json()
    assert hrs["has_pass"] and hrs["hours_left_seconds"] == 50 * 3600
    with env.app.state.session_factory() as db:
        p = db.execute(select(m.Pass).where(m.Pass.checkout_session_id == cid)).scalar_one()
        assert p.expires_at - p.activated_at == timedelta(days=21)
    env.clock.advance(days=21, seconds=1)
    assert env.client.get("/v1/hours", headers=h).json()["has_pass"] is False


def test_pass_not_active_before_payment(env):
    h, _ = env.sign_in()
    env.client.post("/v1/passes/checkout", headers=h, json={
        "accepted_terms_version": env.client.get("/v1/passes/terms").json()["version"]})
    assert env.client.get("/v1/hours", headers=h).json()["has_pass"] is False


def test_webhook_signature_failure(env):
    h, _ = env.sign_in()
    cid = env.buy_pass(h)
    r = env.webhook({"id": "evt_x", "type": "checkout.session.completed",
                     "data": {"object": {"id": cid}}}, secret="whsec_wrong")
    assert r.status_code == 400 and "Stripe" in r.json()["error"]["message"]
    r = env.client.post("/v1/stripe/webhook", content=b"{}")
    assert r.status_code == 400
    with env.app.state.session_factory() as db:
        assert db.execute(select(func.count()).select_from(m.StripeEvent)).scalar_one() == 1  # only the real one


def test_duplicate_webhook_does_nothing_twice(env):
    h, _ = env.sign_in()
    cid = env.buy_pass(h)
    env.clock.advance(days=5)
    r = env.webhook({"id": f"evt_{cid}", "type": "checkout.session.completed",
                     "data": {"object": {"id": cid, "payment_status": "paid", "payment_intent": "pi_other"}}})
    assert r.status_code == 200 and r.json()["result"] == "duplicate"
    with env.app.state.session_factory() as db:
        assert db.execute(select(func.count()).select_from(m.Payment)).scalar_one() == 1
        p = db.execute(select(m.Pass)).scalar_one()
        assert p.activated_at.day == 17  # not re-activated 5 days later


def test_second_event_for_active_pass_is_ignored(env):
    h, _ = env.sign_in()
    cid = env.buy_pass(h)
    r = env.webhook({"id": "evt_new", "type": "checkout.session.completed", "data": {"object": {"id": cid}}})
    assert r.json()["result"] == "ignored"


def test_other_events_and_unknown_sessions_are_ignored(env):
    assert env.webhook({"id": "e1", "type": "charge.succeeded", "data": {"object": {}}}).json()["result"] == "ignored"
    r = env.webhook({"id": "e2", "type": "checkout.session.completed", "data": {"object": {"id": "cs_nope"}}})
    assert r.json()["result"] == "ignored"
    r = env.webhook({"id": "e3", "type": "checkout.session.completed",
                     "data": {"object": {"id": "x", "payment_status": "unpaid"}}})
    assert r.json()["result"] == "ignored"


def test_cannot_buy_a_second_pass_while_active(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    v = env.client.get("/v1/passes/terms").json()["version"]
    assert env.client.post("/v1/passes/checkout", headers=h, json={"accepted_terms_version": v}).status_code == 409


def test_stripe_down_at_checkout(env):
    h, _ = env.sign_in()

    class Down(FakeStripeGateway):
        def create_checkout(self, **kw):
            from backend.stripe_gateway import StripeFailure
            raise StripeFailure("down")
    env.app.state.stripe = Down()
    v = env.client.get("/v1/passes/terms").json()["version"]
    r = env.client.post("/v1/passes/checkout", headers=h, json={"accepted_terms_version": v})
    assert r.status_code == 502 and "charged" in r.json()["error"]["message"]


def test_real_gateway_refuses_live_keys():
    import pytest

    from backend.config import ConfigError
    from backend.stripe_gateway import StripeSdkGateway
    with pytest.raises(ConfigError, match="test-mode"):
        StripeSdkGateway("sk_live_abc", "whsec_x")

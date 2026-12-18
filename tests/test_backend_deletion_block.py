"""Account deletion waits while money is still owed to the person or still on its way."""

from datetime import timedelta

from sqlalchemy import select

from backend import models as m
from backend.config import CHECKOUT_LIFETIME_MINUTES


def _error(r):
    assert r.status_code == 409, r.text
    return r.json()["error"]


def _delete(env, h):
    return env.client.delete("/v1/account", headers=h)


def _end_pass(env):
    """Move the clock to one hour after the pass ended: closed, but inside the 7-day refund window."""
    with env.app.state.session_factory() as db:
        p = db.execute(select(m.Pass).where(m.Pass.status == "active")).scalars().first()
        env.clock.now = p.expires_at + timedelta(hours=1)
        return p.expires_at + timedelta(days=7)


def _checkout(env, h):
    v = env.client.get("/v1/passes/terms").json()["version"]
    r = env.client.post("/v1/passes/checkout", headers=h, json={"accepted_terms_version": v})
    assert r.status_code == 200, r.text
    return r.json()["checkout_id"]


def _event(env, cid, typ, status):
    return env.webhook({"id": f"evt_{typ}_{cid}", "type": typ, "data": {"object": {
        "id": cid, "payment_status": status, "payment_intent": f"pi_{cid}", "amount_total": 25000, "currency": "usd"}}})


def test_an_ended_pass_still_in_its_refund_window_blocks_deletion(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.usage(h, "s1", 3600, 1.0)                    # counted at the live floor: $1.26 -> refund $248.74
    closes = _end_pass(env)
    e = _error(_delete(env, h))
    assert e["code"] == "refund_available"
    assert e["refund_cents"] == 24874
    assert e["refund_open_until"] == closes.isoformat()
    assert "$248.74" in e["message"] and f"{closes:%B} {closes.day}, {closes.year}" in e["message"]
    assert "refund" in e["message"].lower() and "delete" in e["message"].lower()
    assert env.client.get("/v1/refunds/quote", headers=h).status_code == 200      # nothing was deleted


def test_deleting_works_after_the_window_closes(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    closes = _end_pass(env)
    env.clock.now = closes
    assert _delete(env, h).status_code == 204


def test_deleting_works_when_the_refund_would_be_zero(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.usage(h, "big", 3600, 300.0)                 # the cost is above what was paid: refund $0
    _end_pass(env)
    assert env.client.get("/v1/refunds/quote", headers=h).json()["refund_cents"] == 0
    assert _delete(env, h).status_code == 204


def test_a_refunded_pass_does_not_block_deletion(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    assert env.client.post("/v1/refunds", headers=h).status_code == 200
    env.clock.advance(days=1)
    assert _delete(env, h).status_code == 204


def test_an_open_pass_keeps_its_own_code_even_when_an_older_pass_is_refundable(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    _end_pass(env)
    env.buy_pass(h)
    assert _error(_delete(env, h))["code"] == "pass_open"


def test_an_older_refundable_pass_blocks_even_when_the_newer_one_was_refunded(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    _end_pass(env)
    env.buy_pass(h)
    assert env.client.post("/v1/refunds", headers=h).status_code == 200      # refunds the newer one
    e = _error(_delete(env, h))
    assert e["code"] == "refund_available" and e["refund_cents"] == 25000


def test_a_checkout_that_can_still_be_paid_blocks_deletion(env):
    h, _ = env.sign_in()
    _checkout(env, h)
    e = _error(_delete(env, h))
    assert e["code"] == "payment_in_progress" and "payment" in e["message"].lower()
    env.clock.advance(minutes=CHECKOUT_LIFETIME_MINUTES + 1)                  # Stripe no longer accepts it
    assert _delete(env, h).status_code == 204


def test_a_delayed_payment_blocks_deletion_until_stripe_decides(env):
    h, _ = env.sign_in()
    cid = _checkout(env, h)
    assert _event(env, cid, "checkout.session.completed", "unpaid").json()["result"] == "processing"
    env.clock.advance(hours=3)
    assert _error(_delete(env, h))["code"] == "payment_in_progress"
    assert _event(env, cid, "checkout.session.async_payment_failed", "unpaid").json()["result"] == "failed"
    assert _delete(env, h).status_code == 204

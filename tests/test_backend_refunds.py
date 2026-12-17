import pytest

from backend.services.refunds import refund_cents
from backend.stripe_gateway import FakeStripeGateway, StripeFailure


@pytest.mark.parametrize("paid,cost_micro,expected", [
    (25000, 0, 25000),                     # no usage: everything back
    (25000, 4_000_000, 24600),             # $4.00 of AI used
    (25000, 4_000_001, 24599),             # partial cents round the cost up
    (25000, 250_000_000, 0),               # exactly the price: nothing
    (25000, 900_000_000, 0),               # usage over paid: never negative
    (0, 0, 0),
])
def test_refund_formula(paid, cost_micro, expected):
    assert refund_cents(paid, cost_micro) == expected


def test_refund_with_no_usage_is_full(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    assert env.client.get("/v1/refunds/quote", headers=h).json()["refund_cents"] == 25000
    r = env.client.post("/v1/refunds", headers=h).json()
    assert r["refund_cents"] == 25000 and r["pass_ended"] is True
    assert env.stripe.refunds[0]["amount_cents"] == 25000
    assert env.client.get("/v1/hours", headers=h).json()["has_pass"] is False


def test_refund_subtracts_ai_cost_of_hours_used(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.usage(h, "a", 3600, 10.0)
    env.usage(h, "b", 3600, 2.5)
    r = env.client.post("/v1/refunds", headers=h).json()
    assert r["ai_cost_micro_usd"] == 12_500_000 and r["refund_cents"] == 25000 - 1250
    assert env.stripe.refunds[0]["amount_cents"] == 23750


def test_usage_over_paid_refunds_nothing_and_skips_stripe(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.usage(h, "a", 3600, 300.0)
    r = env.client.post("/v1/refunds", headers=h).json()
    assert r["refund_cents"] == 0 and env.stripe.refunds == []


def test_second_refund_is_refused(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    assert env.client.post("/v1/refunds", headers=h).status_code == 200
    r = env.client.post("/v1/refunds", headers=h)
    assert r.status_code == 404 and len(env.stripe.refunds) == 1  # the pass ended, so there is nothing open


def test_second_refund_blocked_by_database_even_if_pass_looks_open(env):
    from backend.errors import ApiError
    from backend.services.refunds import Refunds
    h, account_id = env.sign_in()
    env.buy_pass(h)
    with env.app.state.session_factory() as db:
        from backend.services.passes import Passes
        passes = Passes(db, env.settings, env.clock, env.stripe)
        p = passes.active_pass(account_id)
        refunds = Refunds(db, env.clock, env.stripe, env.settings)
        refunds.request(account_id, p)
        p.status = "active"  # simulate a racing second request that still saw an open pass
        with pytest.raises(ApiError) as e:
            refunds.request(account_id, p)
        assert e.value.status == 409
    assert len(env.stripe.refunds) == 1


def test_stripe_failure_leaves_pass_open_and_retry_works(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.app.state.stripe = FakeStripeGateway(fail_refund=True)
    r = env.client.post("/v1/refunds", headers=h)
    assert r.status_code == 502 and "Nothing was changed" in r.json()["error"]["message"]
    assert env.client.get("/v1/hours", headers=h).json()["has_pass"] is True
    env.app.state.stripe = env.stripe
    assert env.client.post("/v1/refunds", headers=h).status_code == 200


def test_no_pass_no_refund(env):
    h, _ = env.sign_in()
    assert env.client.post("/v1/refunds", headers=h).status_code == 404
    assert env.client.get("/v1/refunds/quote", headers=h).status_code == 404


def test_fake_gateway_refund_failure_type():
    with pytest.raises(StripeFailure):
        FakeStripeGateway(fail_refund=True).refund(payment_intent_id="p", amount_cents=1, idempotency_key="k")

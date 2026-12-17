from sqlalchemy import select

from backend import models as m


def test_usage_is_idempotent_per_session(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    r1 = env.usage(h, "s1", 3600, 1.0).json()
    r2 = env.usage(h, "s1", 3600, 1.0).json()
    r3 = env.usage(h, "s1", 7200, 9.0).json()  # a replay with different numbers changes nothing
    assert (r1["recorded"], r2["recorded"], r3["recorded"]) == (True, False, False)
    assert r3["hours_left_seconds"] == 49 * 3600


def test_cost_floor_blocks_under_reporting(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.usage(h, "s1", 36000, 0.0)  # 10 hours reported as free
    with env.app.state.session_factory() as db:
        cost = db.execute(select(m.UsageRecord.ai_cost_micro_usd)).scalar_one()
        assert cost == 4_620_000  # 600 minutes of speech-to-text


def test_bad_usage_values_rejected(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    for bad in ({"seconds": -1}, {"seconds": 10**7}, {"ai_cost_usd": -1}, {"session_id": "bad id!"}, {"kind": "x"}):
        body = {"session_id": "s", "kind": "live", "seconds": 10, "ai_cost_usd": 0.1, **bad}
        assert env.client.post("/v1/usage", headers=h, json=body).status_code == 422

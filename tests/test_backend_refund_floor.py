"""The refund counts at least a light hour's AI cost for each hour used, never less than what the app reported."""

import pytest

from backend.services.passes import terms_text

SENTENCE = ("For refunds we count at least $1.25 of AI cost for each hour of live sessions and $0.54 for each "
            "hour of mock interviews, even if your app reports less.")


def _quote(env, h):
    return env.client.get("/v1/refunds/quote", headers=h).json()


def test_live_hour_reported_as_nearly_free_still_counts_the_floor(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.usage(h, "a", 3600, 0.01)
    q = _quote(env, h)
    assert q["ai_cost_micro_usd"] == 1_250_000 and q["refund_cents"] == 25000 - 125


def test_mock_hour_floor_is_lower(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.usage(h, "a", 3600, 0.0, kind="mock")
    assert _quote(env, h)["ai_cost_micro_usd"] == 540_000


def test_a_higher_reported_cost_is_never_lowered(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.usage(h, "a", 3600, 10.0)
    env.usage(h, "b", 3600, 2.0, kind="mock")
    assert _quote(env, h)["ai_cost_micro_usd"] == 12_000_000


def test_parts_of_an_hour_count_in_proportion(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.usage(h, "a", 1800, 0.0)
    assert _quote(env, h)["ai_cost_micro_usd"] == 625_000


def test_each_session_is_floored_on_its_own(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.usage(h, "a", 3600, 5.0)       # well above its floor
    env.usage(h, "b", 3600, 0.0)       # floored: the big one does not pay for the small one
    assert _quote(env, h)["ai_cost_micro_usd"] == 5_000_000 + 1_250_000


def test_leased_time_with_no_report_counts_its_floor(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    assert env.client.post("/v1/session/credentials", headers=h, json={"session_id": "L", "kind": "live"}
                           ).status_code == 200
    q = _quote(env, h)   # one lease debits 240 s: 240/3600 x $1.25
    assert q["ai_cost_micro_usd"] == 83_333
    assert q["breakdown"]["live"]["seconds"] == 240


def test_a_mock_report_on_a_live_lease_gets_the_live_floor(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.client.post("/v1/session/credentials", headers=h, json={"session_id": "L", "kind": "live"})
    for _ in range(14):                      # 15 leases x 240 s = one hour
        env.clock.advance(seconds=240)
        env.client.post("/v1/session/credentials", headers=h, json={"session_id": "L", "kind": "live"})
    env.usage(h, "L", 3600, 0.0, kind="mock")  # a modified app calling a live hour a mock hour
    q = _quote(env, h)
    assert q["breakdown"]["mock"]["seconds"] == 0 and q["breakdown"]["live"]["seconds"] == 3600
    assert q["ai_cost_micro_usd"] == 1_250_000


def test_mock_leases_get_the_mock_floor(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.client.post("/v1/session/credentials", headers=h, json={"session_id": "M", "kind": "mock"})
    assert _quote(env, h)["ai_cost_micro_usd"] == 36_000      # 240/3600 x $0.54


def test_free_mock_time_is_not_counted(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.client.post("/v1/free-mock/claim", headers=h, json={"session_id": "f1"})
    env.usage(h, "f1", 900, 0.5, kind="free_mock")
    assert _quote(env, h)["ai_cost_micro_usd"] == 0


def test_quote_shows_the_breakdown(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.usage(h, "a", 3600, 0.01)
    env.usage(h, "b", 1800, 0.20, kind="mock")
    q = _quote(env, h)
    assert q["breakdown"]["live"] == {"seconds": 3600, "reported_ai_cost_micro_usd": 462_000,
                                      "counted_ai_cost_micro_usd": 1_250_000, "floor_usd_per_hour": 1.25}
    assert q["breakdown"]["mock"] == {"seconds": 1800, "reported_ai_cost_micro_usd": 231_000,
                                      "counted_ai_cost_micro_usd": 270_000, "floor_usd_per_hour": 0.54}
    assert q["ai_cost_micro_usd"] == 1_520_000 == sum(
        v["counted_ai_cost_micro_usd"] for v in q["breakdown"].values())


def test_refund_request_uses_the_floored_cost(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.usage(h, "a", 3600, 0.0)
    r = env.client.post("/v1/refunds", headers=h).json()
    assert r["ai_cost_micro_usd"] == 1_250_000 and r["refund_cents"] == 24875
    assert env.stripe.refunds[0]["amount_cents"] == 24875
    assert r["breakdown"]["live"]["counted_ai_cost_micro_usd"] == 1_250_000


def test_floor_does_not_change_hours_used(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.usage(h, "a", 3600, 0.0)
    assert env.client.get("/v1/hours", headers=h).json()["hours_left_seconds"] == 49 * 3600


def test_a_pass_bought_under_changed_settings_stores_and_uses_those_floors(env):
    from backend.services.refunds import Refunds
    h, account_id = env.sign_in()
    env.app.state.settings = env.settings.__class__(**{**env.settings.__dict__, "min_ai_cost_per_hour_usd": 2.0})
    env.buy_pass(h)
    env.usage(h, "a", 3600, 0.0)
    with env.app.state.session_factory() as db:
        from backend.services.passes import Passes
        p = Passes(db, env.settings, env.clock, env.stripe).latest_pass(account_id)
        assert Refunds(db, env.clock, env.stripe, env.settings).quote(p)["ai_cost_micro_usd"] == 2_000_000


def test_the_terms_version_was_bumped_for_the_new_floor():
    from backend.services.passes import TERMS_VERSION, terms_version
    assert TERMS_VERSION == "2026-12-17.3" and terms_version() == TERMS_VERSION


def test_terms_say_it_in_plain_words(env):
    assert SENTENCE in terms_text()
    assert SENTENCE in env.client.get("/v1/passes/terms").json()["text"]
    t = env.client.get("/v1/passes/terms").json()
    assert t["min_ai_cost_per_hour_usd"] == {"live": 1.25, "mock": 0.54}


def test_terms_follow_changed_settings():
    assert "at least $2.00 of AI cost for each hour of live sessions and $0.80 for each hour" in terms_text(
        floor_live=2.0, floor_mock=0.8)


@pytest.mark.parametrize("seconds", [1, 59, 3599])
def test_tiny_sessions_floor_in_proportion(env, seconds):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.usage(h, "a", seconds, 0.0)
    q = _quote(env, h)
    assert q["ai_cost_micro_usd"] == round(seconds / 3600 * 1_250_000)
    assert q["refund_cents"] <= 25000

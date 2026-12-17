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


def test_cap_enforced_on_session_start(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    body = {"session_id": "s9", "kind": "live"}
    assert env.client.post("/v1/session/credentials", headers=h, json=body).status_code == 200
    env.usage(h, "s9", 240, 0.1)  # the lease above debited 240 s; the report says the same
    for i in range(4):
        env.usage(h, f"big{i}", 12 * 3600, 5)
    env.usage(h, "b", 2 * 3600 - 241, 5)
    ok = env.client.post("/v1/session/credentials", headers=h, json={"session_id": "s10", "kind": "live"})
    assert ok.status_code == 200 and ok.json()["max_seconds"] == 1
    r = env.client.post("/v1/session/credentials", headers=h, json={"session_id": "s11", "kind": "live"})
    assert r.status_code == 402 and "50 hours" in r.json()["error"]["message"]
    assert env.client.get("/v1/hours", headers=h).json()["hours_left_seconds"] == 0


def test_usage_without_pass_rejected_but_free_mock_allowed(env):
    h, _ = env.sign_in()
    assert env.usage(h, "s1", 60, 0.1).status_code == 402
    env.client.post("/v1/free-mock/claim", headers=h, json={"session_id": "f1"})
    assert env.usage(h, "f1", 600, 0.2, kind="free_mock").status_code == 200


def test_free_mock_time_does_not_use_pass_hours(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.client.post("/v1/free-mock/claim", headers=h, json={"session_id": "f1"})
    assert env.usage(h, "f1", 900, 0.2, kind="free_mock").status_code == 200
    assert env.client.get("/v1/hours", headers=h).json()["hours_left_seconds"] == 50 * 3600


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


def test_credentials_flow_and_failures(env):
    h, _ = env.sign_in()
    body = {"session_id": "s1", "kind": "live"}
    assert env.client.post("/v1/session/credentials", headers=h, json=body).status_code == 402  # no pass
    env.buy_pass(h)
    r = env.client.post("/v1/session/credentials", headers=h, json=body).json()
    assert {c["provider"] for c in r["credentials"]} == {"deepgram", "anthropic"}
    assert {c["provider"]: c["expires_in_seconds"] for c in r["credentials"]} == {"deepgram": 60, "anthropic": 300}
    assert r["lease_seconds"] == 300 and r["renew_after_seconds"] == 240
    assert env.minter.minted == ["s1"]
    env.client.post("/v1/auth/sign-out", headers=h)
    assert env.client.post("/v1/session/credentials", headers=h, json=body).status_code == 401


def test_credentials_unconfigured_minter(env):
    from backend.credentials import UnconfiguredCredentialMinter
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.app.state.minter = UnconfiguredCredentialMinter()
    r = env.client.post("/v1/session/credentials", headers=h, json={"session_id": "s", "kind": "mock"})
    assert r.status_code == 503


def test_free_mock_credentials_need_the_claim(env):
    h, _ = env.sign_in()
    body = {"session_id": "f1", "kind": "free_mock"}
    assert env.client.post("/v1/session/credentials", headers=h, json=body).status_code == 403
    env.client.post("/v1/free-mock/claim", headers=h, json={"session_id": "f1"})
    r = env.client.post("/v1/session/credentials", headers=h, json=body)
    assert r.status_code == 200 and r.json()["max_seconds"] == 900

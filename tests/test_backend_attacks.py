"""Attacks a modified app (or a second account) could try. Each test reproduces a bug found in review."""

from backend.config import PASS_SECONDS_CAP


def test_paid_session_cannot_be_reported_as_free_mock(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    r = env.usage(h, "live-1", 10 * 3600, 50.0, kind="free_mock")
    assert r.status_code == 409
    assert env.client.get("/v1/refunds/quote", headers=h).json()["refund_cents"] == 25000  # nothing recorded
    assert env.client.get("/v1/hours", headers=h).json()["hours_left_seconds"] == PASS_SECONDS_CAP


def test_only_the_claimed_free_mock_session_is_free(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.client.post("/v1/free-mock/claim", headers=h, json={"session_id": "f1"})
    assert env.usage(h, "other", 600, 1.0, kind="free_mock").status_code == 409
    assert env.usage(h, "f1", 600, 0.2, kind="free_mock").status_code == 200

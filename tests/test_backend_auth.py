import pytest
from sqlalchemy import select

from backend.models import AuthSession, LoginCode
from backend.security import hash_token


def test_sign_in_flow_and_sign_out(env):
    h, _ = env.sign_in()
    assert env.client.get("/v1/hours", headers=h).status_code == 200
    assert env.client.post("/v1/auth/sign-out", headers=h).status_code == 204
    r = env.client.get("/v1/hours", headers=h)
    assert r.status_code == 401 and "signed out" in r.json()["error"]["message"].lower()


def test_code_and_token_stored_hashed(env):
    h, _ = env.sign_in()
    token = h["Authorization"].split()[1]
    with env.app.state.session_factory() as db:
        assert db.execute(select(AuthSession).where(AuthSession.token_hash == token)).first() is None
        assert db.execute(select(AuthSession).where(AuthSession.token_hash == hash_token(token))).first()
    env.client.post("/v1/auth/request-code", json={"email": "b@example.com"})
    with env.app.state.session_factory() as db:
        row = db.execute(select(LoginCode).where(LoginCode.email == "b@example.com")).scalar_one()
        assert env.email.last_code("b@example.com") not in row.code_hash and len(row.code_hash) == 64


def test_code_expires_after_ten_minutes(env):
    env.client.post("/v1/auth/request-code", json={"email": "a@example.com"})
    code = env.email.last_code("a@example.com")
    env.clock.advance(minutes=10, seconds=1)
    r = env.client.post("/v1/auth/verify-code", json={"email": "a@example.com", "code": code})
    assert r.status_code == 401


def test_code_is_single_use(env):
    env.client.post("/v1/auth/request-code", json={"email": "a@example.com"})
    body = {"email": "a@example.com", "code": env.email.last_code("a@example.com")}
    assert env.client.post("/v1/auth/verify-code", json=body).status_code == 200
    assert env.client.post("/v1/auth/verify-code", json=body).status_code == 401


def test_otp_brute_force_is_stopped_even_with_the_right_code_after(env):
    env.client.post("/v1/auth/request-code", json={"email": "a@example.com"})
    real = env.email.last_code("a@example.com")
    wrong = "000000" if real != "000000" else "111111"
    body = {"email": "a@example.com", "code": wrong}
    codes = [env.client.post("/v1/auth/verify-code", json=body).status_code for _ in range(5)]
    assert codes == [401] * 5
    r = env.client.post("/v1/auth/verify-code", json={"email": "a@example.com", "code": real})
    assert r.status_code == 429 and "new code" in r.json()["error"]["message"]


def test_code_request_rate_limit(env):
    statuses = []
    for _ in range(7):
        env.clock.advance(minutes=1)
        statuses.append(env.client.post("/v1/auth/request-code", json={"email": "a@example.com"}).status_code)
    assert statuses == [202] * 5 + [429] * 2
    r = env.client.post("/v1/auth/request-code", json={"email": "z@example.com"})
    r2 = env.client.post("/v1/auth/request-code", json={"email": "z@example.com"})  # same minute
    assert (r.status_code, r2.status_code) == (202, 429)


def test_per_ip_limit(env):
    codes = [env.client.post("/v1/auth/request-code", json={"email": f"u{i}@example.com"}).status_code
             for i in range(22)]
    assert codes[:20] == [202] * 20 and codes[20] == 429


def test_bad_email_and_unconfigured_email(env, tmp_path):
    assert env.client.post("/v1/auth/request-code", json={"email": "nope"}).status_code == 422
    from fastapi.testclient import TestClient

    from backend.app import create_app
    app = create_app(env.settings, stripe=env.stripe, clock=env.clock)
    r = TestClient(app).post("/v1/auth/request-code", json={"email": "a@example.com"})
    assert r.status_code == 503 and "later" in r.json()["error"]["message"]


def test_missing_and_bad_token(env):
    assert env.client.get("/v1/hours").status_code == 401
    assert env.client.get("/v1/hours", headers={"Authorization": "Bearer " + "q" * 40}).status_code == 401


def test_expired_session(env):
    h, _ = env.sign_in()
    env.clock.advance(days=31)
    assert env.client.get("/v1/hours", headers=h).status_code == 401


def test_email_is_case_insensitive_one_account(env):
    _, a = env.sign_in("A@Example.com")
    _, b = env.sign_in("a@example.com")
    assert a == b


def test_delete_account_removes_everything_but_payments(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.usage(h, "s1", 600, 0.5)
    env.client.post("/v1/free-mock/claim", headers=h, json={"session_id": "m1"})
    env.client.post("/v1/session/credentials", headers=h, json={"session_id": "m1", "kind": "free_mock"})
    env.clock.advance(days=29)  # an open pass or an open refund window blocks deletion; both are over
    assert env.client.delete("/v1/account", headers=h).status_code == 204
    from backend import models as m
    with env.app.state.session_factory() as db:
        for table in (m.Account, m.AuthSession, m.Pass, m.UsageRecord, m.FreeMockClaim, m.LoginCode,
                      m.CredentialLease, m.WorkspaceAssignment):
            assert db.execute(select(table)).first() is None, table.__tablename__
        pay = db.execute(select(m.Payment)).scalar_one()
        assert pay.account_id is None and pay.amount_cents == 25000
    assert env.client.get("/v1/hours", headers=h).status_code == 401


@pytest.mark.parametrize("path", ["/v1/hours", "/v1/free-mock", "/v1/refunds/quote", "/v1/passes/current"])
def test_protected_routes_need_sign_in(env, path):
    assert env.client.get(path).status_code == 401

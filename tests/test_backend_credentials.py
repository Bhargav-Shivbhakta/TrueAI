import json

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from backend import models as m
from backend.app import create_app
from backend.config import ConfigError
from backend.credentials import LeaseRequest
from backend.jwt_signer import LocalKeySigner
from backend.minters import (
    BedrockMinter,
    FakeDeepgramGrants,
    FakeStsClient,
    WifMinter,
    Workspace,
    bedrock_policy,
    parse_workspaces,
)

ISS, AUD = "https://issuer.test", "aud-test"


def wif_env(env, workspaces=2):
    signer = LocalKeySigner.generate()
    dg = FakeDeepgramGrants()
    spaces = [Workspace(f"fdrl_{i}", f"wrkspc_{i}") for i in range(workspaces)]
    minter = WifMinter(signer, dg, ISS, AUD, "org-1", spaces)
    settings = env.settings.__class__(**{**env.settings.__dict__, "oidc_issuer": ISS})
    app = create_app(settings, stripe=env.stripe, email=env.email, minter=minter, clock=env.clock, signer=signer)
    env.app, env.client = app, TestClient(app)
    return signer, dg


def req(**kw):
    from backend.db import utcnow
    return LeaseRequest(**{"account_id": "acct1", "session_id": "s1", "shard": 0, "now": utcnow(),
                           "lease_seconds": 300, "deepgram_ttl_seconds": 60, **kw})


def test_lease_refused_when_hours_are_gone(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    for i in range(5):
        env.usage(h, f"u{i}", 12 * 3600, 5)
    r = env.client.post("/v1/session/credentials", headers=h, json={"session_id": "s", "kind": "live"})
    assert r.status_code == 402 and env.minter.minted == []


def test_wif_lease_end_to_end(env):
    _, dg = wif_env(env)
    h, account_id = env.sign_in()
    env.buy_pass(h)
    r = env.client.post("/v1/session/credentials", headers=h, json={"session_id": "s1", "kind": "live"}).json()
    by = {c["provider"]: c for c in r["credentials"]}
    assert by["deepgram"]["details"]["mip_opt_out"] is True and by["deepgram"]["details"]["max_sockets"]["listen"] == 1
    assert dg.calls == [60]
    a = by["anthropic"]
    assert a["details"]["organization_id"] == "org-1" and a["details"]["federation_rule_id"].startswith("fdrl_")
    jwks = env.client.get("/.well-known/jwks.json").json()
    key = jwt.PyJWK(jwks["keys"][0]).key
    claims = jwt.decode(a["token"], key, algorithms=["ES256"], audience=AUD, issuer=ISS, options={"verify_exp": False})
    assert claims["sub"] == f"user:{account_id}" and claims["exp"] - claims["iat"] == 300
    assert jwt.get_unverified_header(a["token"])["kid"] == jwks["keys"][0]["kid"]
    assert set(claims) == {"iss", "aud", "sub", "iat", "exp", "jti", "shard"}  # no email, no content


def test_jwks_matches_signing_key_and_discovery(env):
    signer, _ = wif_env(env)
    token = signer.sign({"sub": "x"})
    key = jwt.PyJWK(env.client.get("/.well-known/jwks.json").json()["keys"][0]).key
    assert jwt.decode(token, key, algorithms=["ES256"])["sub"] == "x"
    assert "d" not in env.client.get("/.well-known/jwks.json").json()["keys"][0]  # public part only
    disc = env.client.get("/.well-known/openid-configuration").json()
    assert disc["issuer"] == ISS and disc["jwks_uri"] == ISS + "/.well-known/jwks.json"


def test_jwks_absent_without_signer(env):
    assert env.client.get("/.well-known/jwks.json").status_code == 404
    assert env.client.get("/.well-known/openid-configuration").status_code == 404


def test_jti_unique_and_expiry_follows_lease(env):
    signer = LocalKeySigner.generate()
    mn = WifMinter(signer, FakeDeepgramGrants(), ISS, AUD, "org", [Workspace("r", "w")])
    tokens = [mn.mint(req())[1].token for _ in range(20)]
    jtis = {jwt.decode(t, options={"verify_signature": False})["jti"] for t in tokens}
    assert len(jtis) == 20
    c = jwt.decode(tokens[0], options={"verify_signature": False})
    assert c["exp"] - c["iat"] == 300


def test_workspaces_assigned_round_robin_and_sticky(env):
    wif_env(env, workspaces=2)
    seen = []
    for i in range(3):
        h, _ = env.sign_in(f"u{i}@example.com")
        env.buy_pass(h)
        r = env.client.post("/v1/session/credentials", headers=h, json={"session_id": "s", "kind": "live"}).json()
        seen.append({c["provider"]: c for c in r["credentials"]}["anthropic"]["details"]["workspace_id"])
        again = env.client.post("/v1/session/credentials", headers=h, json={"session_id": "s", "kind": "live"}).json()
        assert {c["provider"]: c for c in again["credentials"]}["anthropic"]["details"]["workspace_id"] == seen[-1]
    assert seen == ["wrkspc_0", "wrkspc_1", "wrkspc_0"]


def test_lease_rate_limit_per_user_per_minute_and_per_day(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    body = {"session_id": "s", "kind": "live"}
    codes = [env.client.post("/v1/session/credentials", headers=h, json=body).status_code for _ in range(6)]
    assert codes == [200] * 4 + [429] * 2
    env.clock.advance(minutes=2)
    assert env.client.post("/v1/session/credentials", headers=h, json=body).status_code == 200


def _account(env, db):
    return db.execute(select(m.Account.id)).scalar_one()


def test_daily_cap_applies(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    with env.app.state.session_factory() as db:
        acct = _account(env, db)
        for i in range(env.settings.max_leases_per_day):
            db.add(m.CredentialLease(account_id=acct, issued_at=env.clock() - __import__("datetime").timedelta(
                hours=1 + i % 20)))
        db.commit()
    r = env.client.post("/v1/session/credentials", headers=h, json={"session_id": "s", "kind": "live"})
    assert r.status_code == 429 and "limit" in r.json()["error"]["message"]


def test_lease_log_holds_only_user_time_session_and_pass(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.client.post("/v1/session/credentials", headers=h, json={"session_id": "s", "kind": "live"})
    cols = {c.name for c in m.CredentialLease.__table__.columns}
    assert cols == {"id", "account_id", "issued_at", "pass_id", "session_id", "kind", "debit_seconds"}
    with env.app.state.session_factory() as db:
        assert db.execute(select(func.count()).select_from(m.CredentialLease)).scalar_one() == 1


def test_failed_mint_is_not_logged_as_a_lease(env):
    from backend.credentials import UnconfiguredCredentialMinter
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.app.state.minter = UnconfiguredCredentialMinter()
    assert env.client.post("/v1/session/credentials", headers=h, json={"session_id": "s", "kind": "mock"}
                           ).status_code == 503
    with env.app.state.session_factory() as db:
        assert db.execute(select(func.count()).select_from(m.CredentialLease)).scalar_one() == 0


def test_bedrock_minter_policy_and_session():
    sts, dg = FakeStsClient(), FakeDeepgramGrants()
    out = BedrockMinter(sts, dg, "arn:aws:iam::123456789012:role/trueai-bedrock").mint(req())
    call = sts.calls[0]
    assert call["duration_seconds"] == 900 and call["tags"] == {"user_id": "acct1"}
    import re
    assert call["source_identity"] == "user-acct1"
    assert re.fullmatch(r"[\w+=,.@-]{2,256}", call["source_identity"])  # the STS pattern
    assert re.fullmatch(r"[\w+=,.@-]{2,64}", call["session_name"])
    assert all(":123456789012:" in r for r in json.loads(call["policy"])["Statement"][0]["Resource"]
               if "inference-profile" in r)
    pol = json.loads(call["policy"])
    assert pol["Statement"][0]["Action"] == ["bedrock:InvokeModelWithResponseStream"]
    assert len(call["policy"]) <= 2048
    assert all("claude-opus-5-5" in r or "claude-haiku-5-5" in r for r in pol["Statement"][0]["Resource"])
    assert {c.provider for c in out} == {"deepgram", "bedrock"} and dg.calls == [60]
    assert bedrock_policy(("anthropic.x",)).count("anthropic.x") == 2


def test_no_long_lived_key_in_any_response(env):
    wif_env(env)
    h, _ = env.sign_in()
    env.buy_pass(h)
    r = env.client.post("/v1/session/credentials", headers=h, json={"session_id": "s", "kind": "live"})
    assert "sk-ant" not in r.text and "Token " not in r.text


def test_parse_workspaces():
    assert parse_workspaces("r1:w1, r2:w2") == [Workspace("r1", "w1"), Workspace("r2", "w2")]
    for bad in ("", "r1", ":w"):
        with pytest.raises(ConfigError):
            parse_workspaces(bad)


def test_signer_rejects_wrong_curve_and_loads_pem():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    with pytest.raises(ValueError):
        LocalKeySigner(ec.generate_private_key(ec.SECP384R1()))
    key = ec.generate_private_key(ec.SECP256R1())
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode()
    assert LocalKeySigner.from_pem(pem).kid == LocalKeySigner(key).kid

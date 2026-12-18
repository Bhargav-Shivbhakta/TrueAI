"""The backend stores accounts, payments and hours only. These tests fail if that ever changes."""

import json
import logging
import re

import pytest

from backend.db import Base

FORBIDDEN = re.compile(r"audio|transcript|resume|cv_|prompt|answer|question|speech|voice|recording|screenshot|"
                       r"image|photo|content|body|message|note|text|profile|card|project|job_desc|response", re.I)


def test_schema_has_no_columns_for_user_content():
    import backend.models  # noqa: F401  (registers the tables)
    bad = [f"{t.name}.{c.name}" for t in Base.metadata.sorted_tables for c in t.columns if FORBIDDEN.search(c.name)]
    assert bad == []
    assert {t.name for t in Base.metadata.sorted_tables} == {
        "accounts", "login_codes", "auth_sessions", "passes", "payments", "stripe_events", "usage_records",
        "free_mock_claims", "free_mock_eligibility", "refunds", "credential_leases", "workspace_assignments"}


def test_no_string_column_is_big_enough_for_content():
    import backend.models  # noqa: F401
    big = [f"{t.name}.{c.name}" for t in Base.metadata.sorted_tables for c in t.columns
           if getattr(c.type, "length", None) is None and c.type.__class__.__name__ in ("String", "Text")]
    assert big == []  # every text column has a short fixed length


FIELDS = ["audio", "transcript", "resume", "prompt", "answer", "question", "profile", "notes"]


@pytest.mark.parametrize("field", FIELDS)
def test_bodies_with_content_fields_are_rejected(env, field):
    h, _ = env.sign_in()
    env.buy_pass(h)
    posts = [
        ("/v1/usage", {"session_id": "s1", "kind": "live", "seconds": 5, "ai_cost_usd": 0.1}),
        ("/v1/session/credentials", {"session_id": "s1", "kind": "live"}),
        ("/v1/free-mock/claim", {"session_id": "s1"}),
        ("/v1/free-mock/finish", {"session_id": "s1", "seconds_used": 5}),
        ("/v1/passes/checkout", {"accepted_terms_version": "x"}),
        ("/v1/auth/request-code", {"email": "q@example.com"}),
    ]
    for path, body in posts:
        r = env.client.post(path, headers=h, json={**body, field: "my secret interview answer"})
        assert r.status_code == 422, path
        assert field in r.json()["error"]["message"]
        assert "secret interview answer" not in r.text  # values are never echoed back
    with env.app.state.session_factory() as db:
        from sqlalchemy import func, select

        from backend.models import UsageRecord
        assert db.execute(select(func.count()).select_from(UsageRecord)).scalar_one() == 0


def test_oversized_bodies_are_refused(env):
    h, _ = env.sign_in()
    big = json.dumps({"session_id": "s", "kind": "live", "seconds": 1, "ai_cost_usd": 0, "x": "a" * 70_000})
    r = env.client.post("/v1/usage", headers={**h, "content-type": "application/json"}, content=big)
    assert r.status_code == 413 and "too big" in r.json()["error"]["message"]


def test_oversized_body_without_content_length(env):
    def chunks():
        for _ in range(100):
            yield b"a" * 1000
    r = env.client.post("/v1/auth/request-code", content=chunks(), headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_cors_is_off(env):
    r = env.client.options("/v1/hours", headers={"Origin": "https://evil.example",
                                                 "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in r.headers
    r = env.client.get("/v1/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_health_and_no_public_docs(env):
    assert env.client.get("/v1/health").json() == {"status": "ok"}
    assert env.client.get("/docs").status_code == 404 and env.client.get("/openapi.json").status_code == 404


def test_logs_never_contain_bodies_emails_or_tokens(env, caplog):
    caplog.set_level(logging.INFO, logger="trueai")
    logging.getLogger("trueai").propagate = True
    h, _ = env.sign_in("private.person@example.com")
    env.usage(h, "s1", 5, 0.1)
    env.client.post("/v1/usage", headers=h, json={"transcript": "hello there"})
    text = "\n".join(r.getMessage() + json.dumps({k: str(v) for k, v in r.__dict__.items()}) for r in caplog.records)
    assert caplog.records
    for secret in ("private.person", "hello there", h["Authorization"].split()[1], env.email.last_code(
            "private.person@example.com")):
        assert secret not in text


def test_json_formatter_only_emits_safe_fields():
    from backend.logging_setup import JsonFormatter
    rec = logging.LogRecord("t", logging.INFO, "f", 1, "hi", None, None)
    rec.password = "hunter2"
    rec.status = 200
    out = json.loads(JsonFormatter().format(rec))
    assert out["status"] == 200 and "password" not in out


def test_errors_are_plain_language(env):
    r = env.client.get("/v1/hours")
    assert set(r.json()) == {"error"} and set(r.json()["error"]) == {"code", "message"}
    assert "Traceback" not in r.text

"""The same guarantees on Postgres, whose locking differs from SQLite's. Skipped unless TRUEAI_TEST_PG_URL points
at a server where the user may create databases, e.g. postgresql+pg8000://postgres@127.0.0.1:54329/postgres."""

import os
import threading
import uuid
from pathlib import Path

import pytest

PG = os.environ.get("TRUEAI_TEST_PG_URL", "")
pytestmark = pytest.mark.skipif(not PG, reason="set TRUEAI_TEST_PG_URL to run the Postgres tests")

if PG:  # pragma: no cover - imports only needed when the server is there
    from alembic import command
    from alembic.autogenerate import compare_metadata
    from alembic.config import Config
    from alembic.migration import MigrationContext
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, func, select, text

    from backend import models as m
    from backend.app import create_app
    from backend.db import Base


@pytest.fixture
def pg_url():  # pragma: no cover
    name = "t_" + uuid.uuid4().hex[:12]
    admin = create_engine(PG, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    url = PG.rsplit("/", 1)[0] + "/" + name
    yield url
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture
def pg_env(pg_url, tmp_path, monkeypatch):  # pragma: no cover
    from conftest import Env
    monkeypatch.setenv("TRUEAI_DATABASE_URL", pg_url)
    command.upgrade(Config(str(Path(__file__).resolve().parents[1] / "backend" / "alembic.ini")), "head")
    e = Env(tmp_path)
    e.settings = e.settings.__class__(**{**e.settings.__dict__, "database_url": pg_url})
    e.app = create_app(e.settings, stripe=e.stripe, email=e.email, minter=e.minter, clock=e.clock)
    e.client = TestClient(e.app)
    yield e
    e.client.close()
    e.app.state.engine.dispose()


def _race(n, fn):  # pragma: no cover
    out, barrier = [], threading.Barrier(n)

    def go(i):
        barrier.wait()
        out.append(fn(i))
    ts = [threading.Thread(target=go, args=(i,)) for i in range(n)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    return out


def test_migrations_match_models_on_postgres(pg_url, monkeypatch):  # pragma: no cover
    monkeypatch.setenv("TRUEAI_DATABASE_URL", pg_url)
    cfg = Config(str(Path(__file__).resolve().parents[1] / "backend" / "alembic.ini"))
    command.upgrade(cfg, "head")
    eng = create_engine(pg_url)
    with eng.connect() as c:
        diff = compare_metadata(MigrationContext.configure(c), Base.metadata)
    eng.dispose()
    assert diff == []
    command.downgrade(cfg, "base")


def test_free_mock_claim_race(pg_env):  # pragma: no cover
    h, _ = pg_env.sign_in()
    codes = _race(8, lambda i: TestClient(pg_env.app).post(
        "/v1/free-mock/claim", headers=h, json={"session_id": f"s{i}"}).status_code)
    assert sorted(codes) == [200] + [409] * 7


def test_free_mock_claim_race_between_two_addresses_of_one_person(pg_env):  # pragma: no cover
    h1, _ = pg_env.sign_in("some.one@gmail.com")
    h2, _ = pg_env.sign_in("someone+x@googlemail.com")
    heads = [h1, h2] * 4
    codes = _race(8, lambda i: TestClient(pg_env.app).post(
        "/v1/free-mock/claim", headers=heads[i], json={"session_id": f"s{i}"}).status_code)
    assert sorted(codes) == [200] + [409] * 7
    with pg_env.app.state.session_factory() as db:
        assert db.execute(select(func.count()).select_from(m.FreeMockEligibility)).scalar_one() == 1


def test_free_mock_eligibility_survives_account_deletion_on_postgres(pg_env):  # pragma: no cover
    h, _ = pg_env.sign_in("gone@example.com")
    assert pg_env.client.post("/v1/free-mock/claim", headers=h, json={"session_id": "m1"}).status_code == 200
    assert pg_env.client.delete("/v1/account", headers=h).status_code == 204
    h2, _ = pg_env.sign_in("gone@example.com")
    assert pg_env.client.post("/v1/free-mock/claim", headers=h2, json={"session_id": "m2"}).status_code == 409


def test_retaking_a_given_back_free_mock_race_on_postgres(pg_env):  # pragma: no cover
    h0, _ = pg_env.sign_in("back@gmail.com")
    assert pg_env.client.post("/v1/free-mock/claim", headers=h0, json={"session_id": "m0"}).status_code == 200
    assert pg_env.client.post("/v1/free-mock/finish", headers=h0, json={"session_id": "m0", "seconds_used": 5}
                              ).json()["given_back"] is True
    h1, _ = pg_env.sign_in("ba.ck@gmail.com")
    h2, _ = pg_env.sign_in("back+2@googlemail.com")
    heads = [h0, h1, h2] * 3
    codes = _race(9, lambda i: TestClient(pg_env.app).post(
        "/v1/free-mock/claim", headers=heads[i], json={"session_id": f"s{i}"}).status_code)
    assert sorted(codes) == [200] + [409] * 8
    with pg_env.app.state.session_factory() as db:
        row = db.execute(select(m.FreeMockEligibility)).scalar_one()
        assert (row.in_use, row.give_backs) == (True, 1)


def test_refund_race_one_stripe_call(pg_env):  # pragma: no cover
    h, _ = pg_env.sign_in()
    pg_env.buy_pass(h)
    codes = _race(6, lambda i: TestClient(pg_env.app).post("/v1/refunds", headers=h).status_code)
    assert codes.count(200) == 1 and set(codes) <= {200, 404, 409}
    assert len(pg_env.stripe.refunds) == 1


def test_webhook_race_activates_once(pg_env):  # pragma: no cover
    h, _ = pg_env.sign_in()
    v = pg_env.client.get("/v1/passes/terms").json()["version"]
    cid = pg_env.client.post("/v1/passes/checkout", headers=h, json={"accepted_terms_version": v}).json()["checkout_id"]
    obj = {"id": cid, "payment_status": "paid", "payment_intent": "pi", "amount_total": 25000, "currency": "usd"}
    results = _race(6, lambda i: pg_env.webhook({"id": f"evt_{i % 2}", "type": "checkout.session.completed",
                                                 "data": {"object": obj}}).status_code)
    assert all(c in (200, 500) for c in results)
    with pg_env.app.state.session_factory() as db:
        assert db.execute(select(func.count()).select_from(m.Payment)).scalar_one() == 1
        assert db.execute(select(m.Pass.status)).scalar_one() == "active"


def test_parallel_code_guesses_stop_at_the_limit(pg_env):  # pragma: no cover
    pg_env.client.post("/v1/auth/request-code", json={"email": "a@example.com"})
    right = pg_env.email.last_code("a@example.com")
    wrong = "000000" if right != "000000" else "111111"
    codes = _race(12, lambda i: TestClient(pg_env.app).post(
        "/v1/auth/verify-code", json={"email": "a@example.com", "code": wrong}).status_code)
    assert codes.count(401) == 5 and codes.count(429) == 7
    r = pg_env.client.post("/v1/auth/verify-code", json={"email": "a@example.com", "code": right})
    assert r.status_code == 429


def test_parallel_right_code_signs_in_once(pg_env):  # pragma: no cover
    pg_env.client.post("/v1/auth/request-code", json={"email": "a@example.com"})
    right = pg_env.email.last_code("a@example.com")
    codes = _race(5, lambda i: TestClient(pg_env.app).post(
        "/v1/auth/verify-code", json={"email": "a@example.com", "code": right}).status_code)
    assert codes.count(200) == 1
    with pg_env.app.state.session_factory() as db:
        assert db.execute(select(func.count()).select_from(m.AuthSession)).scalar_one() == 1


def test_usage_report_race_records_once(pg_env):  # pragma: no cover
    h, _ = pg_env.sign_in()
    pg_env.buy_pass(h)
    codes = _race(6, lambda i: TestClient(pg_env.app).post("/v1/usage", headers=h, json={
        "session_id": "s1", "kind": "live", "seconds": 600, "ai_cost_usd": 0.5}).status_code)
    assert codes == [200] * 6
    with pg_env.app.state.session_factory() as db:
        assert db.execute(select(func.count()).select_from(m.UsageRecord)).scalar_one() == 1


def test_account_deletion_cascades_on_postgres(pg_env):  # pragma: no cover
    h, _ = pg_env.sign_in()
    pg_env.buy_pass(h)
    pg_env.usage(h, "s1", 600, 0.5)
    pg_env.client.post("/v1/free-mock/claim", headers=h, json={"session_id": "m1"})
    pg_env.client.post("/v1/session/credentials", headers=h, json={"session_id": "m1", "kind": "free_mock"})
    pg_env.client.post("/v1/session/credentials", headers=h, json={"session_id": "s2", "kind": "live"})
    pg_env.clock.advance(days=29)  # an open pass or an open refund window blocks deletion; both are over
    assert pg_env.client.delete("/v1/account", headers=h).status_code == 204
    with pg_env.app.state.session_factory() as db:
        for t in (m.Account, m.AuthSession, m.Pass, m.UsageRecord, m.FreeMockClaim, m.LoginCode,
                  m.CredentialLease, m.WorkspaceAssignment, m.Refund):
            assert db.execute(select(t)).first() is None, t.__tablename__
        assert db.execute(select(m.Payment.account_id)).scalar_one() is None

"""The refund rules are stored on each pass when it is bought: later settings never change an earlier pass."""

from dataclasses import replace
from datetime import timedelta
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select, text

from backend import models as m


def _only_pass(env) -> m.Pass:
    with env.app.state.session_factory() as db:
        return db.execute(select(m.Pass)).scalar_one()


def test_the_pass_stores_the_terms_it_was_bought_under(env):
    h, _ = env.sign_in()
    version = env.client.get("/v1/passes/terms").json()["version"]
    env.buy_pass(h)
    p = _only_pass(env)
    s = env.settings
    assert (p.terms_version, p.refund_grace_days) == (version, s.refund_grace_days)
    assert (p.min_ai_cost_per_hour_usd, p.min_ai_cost_per_hour_mock_usd) == (
        s.min_ai_cost_per_hour_usd, s.min_ai_cost_per_hour_mock_usd)


def test_changing_settings_after_purchase_does_not_change_that_passes_quote(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.usage(h, "s1", 3600, 0.0)                  # one live hour, reported as nothing: the floor is counted
    before = env.client.get("/v1/refunds/quote", headers=h).json()
    s = env.settings
    assert before["breakdown"]["live"]["floor_usd_per_hour"] == s.min_ai_cost_per_hour_usd
    env.app.state.settings = replace(s, min_ai_cost_per_hour_usd=3.0, min_ai_cost_per_hour_mock_usd=2.0,
                                     refund_grace_days=1)
    after = env.client.get("/v1/refunds/quote", headers=h).json()
    assert after == before


def test_the_stored_grace_days_decide_the_window_not_the_current_setting(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    p = _only_pass(env)
    env.app.state.settings = replace(env.settings, refund_grace_days=1)
    env.clock.now = p.expires_at + timedelta(days=3)              # past 1 day, inside the 7 days it was sold with
    assert env.client.get("/v1/refunds/quote", headers=h).status_code == 200
    assert env.client.delete("/v1/account", headers=h).json()["error"]["code"] == "refund_available"
    env.app.state.settings = replace(env.settings, refund_grace_days=30)
    env.clock.now = p.expires_at + timedelta(days=8)              # inside 30 days now, but over the 7 it had
    assert env.client.get("/v1/refunds/quote", headers=h).json()["error"]["code"] == "refund_window_over"


def test_a_refund_uses_the_stored_floor(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.usage(h, "s1", 3600, 0.0)
    quoted = env.client.get("/v1/refunds/quote", headers=h).json()["refund_cents"]
    env.app.state.settings = replace(env.settings, min_ai_cost_per_hour_usd=3.0)
    r = env.client.post("/v1/refunds", headers=h).json()
    assert r["refund_cents"] == quoted and env.stripe.refunds[-1]["amount_cents"] == quoted


def test_a_checkout_keeps_the_terms_accepted_even_if_settings_change_before_payment(env):
    h, _ = env.sign_in()
    version = env.client.get("/v1/passes/terms").json()["version"]
    r = env.client.post("/v1/passes/checkout", headers=h, json={"accepted_terms_version": version})
    cid = r.json()["checkout_id"]
    env.app.state.settings = replace(env.settings, refund_grace_days=3)
    env.webhook({"id": "e1", "type": "checkout.session.completed", "data": {"object": {
        "id": cid, "payment_status": "paid", "payment_intent": "pi_1", "amount_total": 25000, "currency": "usd"}}})
    p = _only_pass(env)
    assert p.status == "active" and p.terms_version == version and p.refund_grace_days == 7


def test_migration_0006_backfills_existing_passes_from_the_terms_they_were_sold_under(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'm.db'}"
    monkeypatch.setenv("TRUEAI_DATABASE_URL", url)
    cfg = Config(str(Path(__file__).resolve().parents[1] / "backend" / "alembic.ini"))
    command.upgrade(cfg, "0005")
    engine = create_engine(url)
    with engine.begin() as c:
        c.execute(text("INSERT INTO accounts (id, email, created_at, free_mock_give_backs) "
                       "VALUES ('a1', 'a@example.com', '2026-12-01 00:00:00', 0)"))
        c.execute(text("INSERT INTO passes (id, account_id, status, checkout_session_id, amount_cents, "
                       "hours_cap_seconds, created_at) VALUES ('p1', 'a1', 'active', 'cs_1', 25000, 180000, "
                       "'2026-12-01 00:00:00')"))
    command.upgrade(cfg, "head")
    with engine.connect() as c:
        row = c.execute(text("SELECT terms_version, refund_grace_days, min_ai_cost_per_hour_usd, "
                             "min_ai_cost_per_hour_mock_usd FROM passes WHERE id = 'p1'")).one()
    assert tuple(row) == ("2026-12-17.2", 7, 1.26, 0.54)
    engine.dispose()
    command.downgrade(cfg, "0005")

"""Independent attack tests for the refund window, the refund floor, eligibility and one-checkout-at-a-time."""

from datetime import timedelta

from sqlalchemy import select

from backend import models as m


def _lease(env, h, sid, kind="live"):
    return env.client.post("/v1/session/credentials", headers=h, json={"session_id": sid, "kind": kind})


def _passes(env):
    with env.app.state.session_factory() as db:
        return db.execute(select(m.Pass).where(m.Pass.status != "pending")
                          .order_by(m.Pass.activated_at)).scalars().all()


def _new_pass_after_expiry(env, h):
    """Pass A (already bought) ends; a while later the person buys pass B. Returns (A, B)."""
    a = _passes(env)[0]
    env.clock.now = a.expires_at + timedelta(minutes=40)
    env.buy_pass(h)
    first, second = _passes(env)
    return first, second


# ---- usage reports go to the pass their session was leased on ---------------------------------------------

def test_a_late_report_for_an_old_pass_session_is_not_booked_on_the_new_pass(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    assert _lease(env, h, "old").status_code == 200
    _a, b = _new_pass_after_expiry(env, h)
    r = env.usage(h, "old", 3600, 5.0)
    assert r.status_code == 409 and r.json()["error"]["code"] == "pass_ended"
    with env.app.state.session_factory() as db:
        assert db.execute(select(m.UsageRecord).where(m.UsageRecord.pass_id == b.id)).first() is None


def test_a_report_inside_the_old_pass_last_lease_lands_on_the_old_pass(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    a = _passes(env)[0]
    env.clock.now = a.expires_at - timedelta(seconds=30)
    assert _lease(env, h, "last").status_code == 200
    env.clock.now = a.expires_at + timedelta(seconds=10)
    env.buy_pass(h)                                     # B bought right away, while A's last lease still runs
    assert env.usage(h, "last", 600, 1.0).status_code == 200
    with env.app.state.session_factory() as db:
        rec = db.execute(select(m.UsageRecord)).scalar_one()
    assert rec.pass_id == a.id


def test_a_report_for_a_refunded_pass_session_is_refused(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    assert _lease(env, h, "s").status_code == 200
    assert env.client.post("/v1/refunds", headers=h).status_code == 200
    env.buy_pass(h)
    r = env.usage(h, "s", 600, 0.0)
    assert r.status_code == 409 and r.json()["error"]["code"] == "pass_ended"

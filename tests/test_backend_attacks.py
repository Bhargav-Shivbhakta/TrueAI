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


def _lease(env, h, sid, kind="live"):
    return env.client.post("/v1/session/credentials", headers=h, json={"session_id": sid, "kind": kind})


def test_never_reporting_usage_still_uses_up_hours_and_refund(env):
    """A modified app that takes leases and never reports usage got unlimited hours and a full refund."""
    h, _ = env.sign_in()
    env.buy_pass(h)
    for _ in range(30):  # two hours of renewals at the 4-minute renew interval, one session
        assert _lease(env, h, "s").status_code == 200
        env.clock.advance(seconds=240)
    hours = env.client.get("/v1/hours", headers=h).json()
    assert hours["hours_left_seconds"] == PASS_SECONDS_CAP - 30 * 240
    q = env.client.get("/v1/refunds/quote", headers=h).json()
    assert q["ai_cost_micro_usd"] == round(30 * 240 / 3600 * 1.26 * 1_000_000)  # two hours at the live floor
    assert q["refund_cents"] < 25000


def test_fresh_session_id_per_lease_is_still_metered(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    for i in range(10):
        assert _lease(env, h, f"s{i}").status_code == 200
        env.usage(h, f"s{i}", 0, 0.0)  # and reports zero for each
        env.clock.advance(seconds=300)
    assert env.client.get("/v1/hours", headers=h).json()["hours_left_seconds"] == PASS_SECONDS_CAP - 10 * 240


def test_honest_report_longer_than_leases_wins_and_renewals_are_not_double_counted(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    _lease(env, h, "s")
    env.clock.advance(seconds=100)
    _lease(env, h, "s")  # an early renewal overlaps the first lease
    env.usage(h, "s", 1000, 0.5)
    assert env.client.get("/v1/hours", headers=h).json()["hours_left_seconds"] == PASS_SECONDS_CAP - 1000
    h2, _ = env.sign_in("b@example.com")
    env.buy_pass(h2)
    _lease(env, h2, "t")
    env.clock.advance(seconds=100)
    _lease(env, h2, "t")
    env.usage(h2, "t", 30, 0.0)
    # leases at 0 s and 100 s, each debiting 240 s: union is 340 s, not 480 s
    assert env.client.get("/v1/hours", headers=h2).json()["hours_left_seconds"] == PASS_SECONDS_CAP - 340


def test_leases_stop_when_leased_time_reaches_the_cap(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    for i in range(4):
        env.usage(h, f"big{i}", 12 * 3600, 5.0)
    assert env.usage(h, "b", 2 * 3600 - 300, 1.0).status_code == 200
    assert _lease(env, h, "s").status_code == 200   # 300 s left
    env.clock.advance(seconds=240)
    assert _lease(env, h, "s").status_code == 200   # 60 s left
    env.clock.advance(seconds=240)
    assert _lease(env, h, "s").status_code == 402


def test_free_mock_leases_end_with_its_minutes(env):
    """A free-mock claim used to unlock free leases for ever (days later, still 200)."""
    h, _ = env.sign_in()
    env.client.post("/v1/free-mock/claim", headers=h, json={"session_id": "f1"})
    env.clock.advance(minutes=10)
    r = _lease(env, h, "f1", kind="free_mock")
    assert r.status_code == 200 and r.json()["max_seconds"] == 300
    env.clock.advance(minutes=5)
    r = _lease(env, h, "f1", kind="free_mock")
    assert r.status_code == 403 and "ended" in r.json()["error"]["message"]
    env.clock.advance(days=3)
    assert _lease(env, h, "f1", kind="free_mock").status_code == 403


def test_give_back_uses_server_time_not_the_apps_number(env):
    """finish(seconds_used=0) after 14 minutes of leases gave the free mock back."""
    h, _ = env.sign_in()
    env.client.post("/v1/free-mock/claim", headers=h, json={"session_id": "f1"})
    assert _lease(env, h, "f1", kind="free_mock").status_code == 200
    env.clock.advance(minutes=14)
    r = env.client.post("/v1/free-mock/finish", headers=h, json={"session_id": "f1", "seconds_used": 0}).json()
    assert r["given_back"] is False
    assert env.client.post("/v1/free-mock/claim", headers=h, json={"session_id": "f2"}).status_code == 409


def test_claim_finish_loop_gives_back_only_once(env):
    """Claim, lease, finish within 2 minutes, repeat: each loop handed out fresh provider keys."""
    h, _ = env.sign_in()
    given = []
    for i in range(5):
        env.client.post("/v1/free-mock/claim", headers=h, json={"session_id": f"f{i}"})
        _lease(env, h, f"f{i}", kind="free_mock")
        env.clock.advance(seconds=30)
        given.append(env.client.post("/v1/free-mock/finish", headers=h,
                                     json={"session_id": f"f{i}", "seconds_used": 10}).json().get("given_back"))
    assert given == [True, False, None, None, None]  # after the second loop there is no claim to finish


def _checkout(env, h):
    v = env.client.get("/v1/passes/terms").json()["version"]
    return env.client.post("/v1/passes/checkout", headers=h, json={"accepted_terms_version": v}).json()["checkout_id"]


def _paid(cid, eid, **extra):
    obj = {"id": cid, "payment_status": "paid", "payment_intent": "pi_1", "amount_total": 25000, "currency": "usd"}
    return {"id": eid, "type": "checkout.session.completed", "data": {"object": {**obj, **extra}}}


def test_webhook_without_payment_status_does_not_activate(env):
    h, _ = env.sign_in()
    cid = _checkout(env, h)
    ev = _paid(cid, "e1")
    del ev["data"]["object"]["payment_status"]
    assert env.webhook(ev).json()["result"] == "ignored"
    assert env.client.get("/v1/hours", headers=h).json()["has_pass"] is False


def test_webhook_with_wrong_amount_or_currency_does_not_activate(env):
    h, _ = env.sign_in()
    cid = _checkout(env, h)
    assert env.webhook(_paid(cid, "e1", amount_total=100)).json()["result"] == "rejected"
    assert env.webhook(_paid(cid, "e2", currency="eur")).json()["result"] == "rejected"
    ev = _paid(cid, "e3")
    del ev["data"]["object"]["amount_total"]
    assert env.webhook(ev).json()["result"] == "rejected"
    assert env.client.get("/v1/hours", headers=h).json()["has_pass"] is False
    assert env.webhook(_paid(cid, "e4")).json()["result"] == "activated"


def test_delayed_payment_activates_on_async_success(env):
    """A delayed payment method (completed + unpaid, then async_payment_succeeded) was paid but never activated."""
    h, _ = env.sign_in()
    cid = _checkout(env, h)
    assert env.webhook(_paid(cid, "e1", payment_status="unpaid")).json()["result"] == "processing"
    ev = _paid(cid, "e2")
    ev["type"] = "checkout.session.async_payment_succeeded"
    assert env.webhook(ev).json()["result"] == "activated"
    assert env.client.get("/v1/hours", headers=h).json()["has_pass"] is True


def test_no_lease_or_usage_lands_on_a_pass_while_its_refund_is_in_flight(env):
    """The pass stayed 'active' during the Stripe call, so leases and usage could land after the quote."""
    from backend.stripe_gateway import FakeStripeGateway
    h, _ = env.sign_in()
    env.buy_pass(h)
    seen = {}

    class Racing(FakeStripeGateway):
        def refund(self, **kw):
            seen["lease"] = _lease(env, h, "late").status_code
            seen["usage"] = env.usage(h, "late2", 3600, 20.0).status_code
            return super().refund(**kw)

    env.app.state.stripe = Racing()
    r = env.client.post("/v1/refunds", headers=h)
    assert r.status_code == 200 and r.json()["refund_cents"] == 25000
    assert seen == {"lease": 402, "usage": 402}


def test_failed_refund_reopens_the_pass(env):
    from backend.stripe_gateway import FakeStripeGateway
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.app.state.stripe = FakeStripeGateway(fail_refund=True)
    assert env.client.post("/v1/refunds", headers=h).status_code == 502
    assert _lease(env, h, "s").status_code == 200



def test_oversized_streamed_body_never_reaches_the_handler():
    """The guard cut the body at the limit and let the handler run on the prefix, then swapped in a 413."""
    import asyncio

    from backend.middleware import RequestGuard
    ran, sent = [], []

    async def app(scope, receive, send):
        body = b""
        while True:
            msg = await receive()
            if msg["type"] == "http.disconnect":
                raise OSError("client went away")
            body += msg.get("body", b"")
            if not msg.get("more_body"):
                break
        ran.append(body)  # a side effect, like sending an email
        await send({"type": "http.response.start", "status": 202, "headers": []})
        await send({"type": "http.response.body", "body": b"{}"})

    msgs = [{"type": "http.request", "body": b'{"email": "v@example.com"}', "more_body": True}]
    msgs += [{"type": "http.request", "body": b" " * 1000, "more_body": True} for _ in range(70)]
    msgs += [{"type": "http.request", "body": b"", "more_body": False}]

    async def receive():
        return msgs.pop(0)

    async def send(msg):
        sent.append(msg)

    scope = {"type": "http", "method": "POST", "path": "/v1/auth/request-code", "headers": []}
    asyncio.run(RequestGuard(app, 64 * 1024)(scope, receive, send))
    assert ran == []
    assert sent[0]["status"] == 413


def test_database_errors_never_carry_emails(env):
    """SQLAlchemy puts bound values (emails) in exception text, which ends up in tracebacks and logs."""
    import pytest
    from sqlalchemy.exc import IntegrityError

    from backend import models as m
    from backend.db import utcnow
    with env.app.state.session_factory() as db:
        db.add(m.Account(id="a1", email="private.person@example.com", created_at=utcnow()))
        db.commit()
        db.add(m.Account(id="a2", email="private.person@example.com", created_at=utcnow()))
        with pytest.raises(IntegrityError) as e:
            db.commit()
    assert "private.person" not in str(e.value)


def test_provider_failure_is_a_plain_503_and_not_a_lease(env):
    from sqlalchemy import func, select

    from backend import models as m

    class Broken:
        shards = 1

        def mint(self, req):
            raise ConnectionError("deepgram unreachable")

    h, _ = env.sign_in()
    env.buy_pass(h)
    env.app.state.minter = Broken()
    r = _lease(env, h, "s")
    assert r.status_code == 503 and "Try again" in r.json()["error"]["message"]
    with env.app.state.session_factory() as db:
        assert db.execute(select(func.count()).select_from(m.CredentialLease)).scalar_one() == 0


def test_codes_for_addresses_that_never_sign_in_are_purged(env):
    """A code request for an address that never signed in kept that address in login_codes for ever."""
    from sqlalchemy import select

    from backend import models as m
    env.client.post("/v1/auth/request-code", json={"email": "never@example.com"})
    env.clock.advance(hours=2)
    env.client.post("/v1/auth/request-code", json={"email": "other@example.com"})
    with env.app.state.session_factory() as db:
        assert db.execute(select(m.LoginCode.email)).scalars().all() == ["other@example.com"]


def test_ip_limiter_forgets_old_addresses(monkeypatch):
    """Every address ever seen kept a key for ever: many source addresses (IPv6) grew memory without bound."""
    from backend import app as app_mod
    t = [0.0]
    monkeypatch.setattr(app_mod.time, "monotonic", lambda: t[0])
    lim = app_mod.IpLimiter(max_keys=100)
    for i in range(1000):
        lim.allow(f"ip{i}", 5, 60)
        t[0] += 1.0
    assert len(lim._hits) <= 100
    assert lim.allow("ip999", 1, 60) is False  # recent addresses are still limited


def test_payment_for_a_deleted_account_is_kept_and_flagged(env):
    """Checkout started, account deleted, then paid: the webhook said 'ignored' and no payment record existed."""
    from sqlalchemy import select

    from backend import models as m
    h, _ = env.sign_in()
    cid = _checkout(env, h)
    env.clock.advance(minutes=36)       # deletion waits while the checkout can still be paid
    env.client.delete("/v1/account", headers=h)
    assert env.webhook(_paid(cid, "e1")).json()["result"] == "orphaned"
    assert env.webhook(_paid(cid, "e2")).json()["result"] == "ignored"
    with env.app.state.session_factory() as db:
        pay = db.execute(select(m.Payment)).scalar_one()
        assert pay.account_id is None and pay.amount_cents == 25000 and pay.checkout_session_id == cid

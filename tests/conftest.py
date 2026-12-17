"""Shared fixtures for the backend tests. Everything is fake: no network, no real Stripe, no real email."""

import json
from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.config import Settings
from backend.credentials import FakeCredentialMinter
from backend.emailer import FakeEmailSender
from backend.stripe_gateway import FakeStripeGateway, sign_payload

SECRET = "x" * 40


class FakeClock:
    def __init__(self):
        self.now = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.now

    def advance(self, **kw):
        self.now += timedelta(**kw)


class Env:
    def __init__(self, tmp_path):
        self.clock, self.email, self.stripe = FakeClock(), FakeEmailSender(), FakeStripeGateway()
        self.minter = FakeCredentialMinter()
        self.settings = Settings(secret_key=SECRET, database_url=f"sqlite:///{tmp_path / 'test.db'}")
        self.app = create_app(self.settings, stripe=self.stripe, email=self.email, minter=self.minter,
                              clock=self.clock, create_tables=True)
        self.client = TestClient(self.app)

    def sign_in(self, email="a@example.com"):
        self.clock.advance(minutes=2)  # past the minimum gap between codes
        self.client.post("/v1/auth/request-code", json={"email": email})
        r = self.client.post("/v1/auth/verify-code", json={"email": email, "code": self.email.last_code(email)})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['token']}"}, r.json()["account_id"]

    def buy_pass(self, headers):
        terms = self.client.get("/v1/passes/terms").json()
        r = self.client.post("/v1/passes/checkout", headers=headers,
                             json={"accepted_terms_version": terms["version"]})
        assert r.status_code == 200, r.text
        cid = r.json()["checkout_id"]
        self.webhook({"id": f"evt_{cid}", "type": "checkout.session.completed",
                      "data": {"object": {"id": cid, "payment_status": "paid", "payment_intent": f"pi_{cid}",
                                          "amount_total": 25000, "currency": "usd"}}})
        return cid

    def webhook(self, event, secret=None):
        body = json.dumps(event).encode()
        sig = sign_payload(secret or self.stripe.webhook_secret, body)
        return self.client.post("/v1/stripe/webhook", content=body, headers={"stripe-signature": sig})

    def usage(self, headers, session_id, seconds, cost, kind="live"):
        return self.client.post("/v1/usage", headers=headers, json={
            "session_id": session_id, "kind": kind, "seconds": seconds, "ai_cost_usd": cost})


@pytest.fixture
def env(tmp_path):
    e = Env(tmp_path)
    yield e
    e.client.close()
    e.app.state.engine.dispose()

"""Shared fixtures for the backend tests. Everything is fake: no network, no real Stripe, no real email."""

from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.config import Settings
from backend.emailer import FakeEmailSender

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
        self.clock, self.email = FakeClock(), FakeEmailSender()
        self.settings = Settings(secret_key=SECRET, database_url=f"sqlite:///{tmp_path / 'test.db'}")
        self.app = create_app(self.settings, email=self.email,
                              clock=self.clock, create_tables=True)
        self.client = TestClient(self.app)

    def sign_in(self, email="a@example.com"):
        self.clock.advance(minutes=2)  # past the minimum gap between codes
        self.client.post("/v1/auth/request-code", json={"email": email})
        r = self.client.post("/v1/auth/verify-code", json={"email": email, "code": self.email.last_code(email)})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['token']}"}, r.json()["account_id"]


@pytest.fixture
def env(tmp_path):
    e = Env(tmp_path)
    yield e
    e.client.close()
    e.app.state.engine.dispose()

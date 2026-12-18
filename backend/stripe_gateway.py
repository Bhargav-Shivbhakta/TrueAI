"""Stripe behind one interface. Test mode only: the real gateway refuses any key that is not sk_test_..."""

import hashlib
import hmac
import json
import time
from dataclasses import dataclass, field
from typing import Protocol

from .config import ConfigError


class InvalidSignature(Exception):
    pass


class StripeFailure(Exception):
    """Stripe said no or could not be reached. Safe to retry the same request."""


@dataclass(frozen=True)
class Checkout:
    id: str
    url: str


@dataclass(frozen=True)
class WebhookEvent:
    id: str
    type: str
    data: dict


class StripeGateway(Protocol):
    def create_checkout(self, *, account_id: str, pass_id: str, amount_cents: int,
                        success_url: str, cancel_url: str, expires_in_minutes: int) -> Checkout: ...
    def parse_webhook(self, payload: bytes, signature: str) -> WebhookEvent:
        """Verify the signature and return the event. Raises InvalidSignature."""
        ...
    def refund(self, *, payment_intent_id: str, amount_cents: int, idempotency_key: str) -> str:
        """Returns the Stripe refund id."""
        ...


def sign_payload(secret: str, payload: bytes) -> str:
    return hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()


@dataclass
class FakeStripeGateway:
    webhook_secret: str = "whsec_fake"
    fail_refund: bool = False
    checkouts: list[dict] = field(default_factory=list)
    refunds: list[dict] = field(default_factory=list)

    def create_checkout(self, *, account_id, pass_id, amount_cents, success_url, cancel_url,
                        expires_in_minutes) -> Checkout:
        cid = f"cs_test_{len(self.checkouts) + 1}"
        self.checkouts.append({"id": cid, "account_id": account_id, "pass_id": pass_id, "amount_cents": amount_cents,
                               "success_url": success_url, "cancel_url": cancel_url,
                               "expires_in_minutes": expires_in_minutes})
        return Checkout(cid, f"fake-checkout://{cid}")

    def parse_webhook(self, payload: bytes, signature: str) -> WebhookEvent:
        if not hmac.compare_digest(sign_payload(self.webhook_secret, payload), signature or ""):
            raise InvalidSignature
        try:
            d = json.loads(payload)
            return WebhookEvent(d["id"], d["type"], d["data"]["object"])
        except (ValueError, KeyError, TypeError) as e:
            raise InvalidSignature from e

    def refund(self, *, payment_intent_id, amount_cents, idempotency_key) -> str:
        if self.fail_refund:
            raise StripeFailure("fake failure")
        for r in self.refunds:  # Stripe returns the same refund for a repeated idempotency key
            if r["key"] == idempotency_key:
                return r["id"]
        rid = f"re_test_{len(self.refunds) + 1}"
        self.refunds.append({"id": rid, "key": idempotency_key, "pi": payment_intent_id, "amount_cents": amount_cents})
        return rid


class StripeSdkGateway:  # pragma: no cover - needs a Stripe test account; exercised by hand
    """The real thing, using the `stripe` package (MIT). Imported lazily so the rest runs without it."""

    def __init__(self, secret_key: str, webhook_secret: str):
        if not secret_key.startswith("sk_test_"):
            raise ConfigError("STRIPE_SECRET_KEY must be a Stripe test-mode key (sk_test_...). Live mode is off.")
        if not webhook_secret:
            raise ConfigError("Set STRIPE_WEBHOOK_SECRET.")
        import stripe
        self._stripe, self._key, self._whsec = stripe, secret_key, webhook_secret

    def create_checkout(self, *, account_id, pass_id, amount_cents, success_url, cancel_url,
                        expires_in_minutes) -> Checkout:
        try:
            s = self._stripe.checkout.Session.create(
                api_key=self._key, mode="payment", success_url=success_url, cancel_url=cancel_url,
                expires_at=int(time.time()) + expires_in_minutes * 60,  # Stripe's minimum is 30 minutes
                client_reference_id=pass_id, metadata={"pass_id": pass_id},
                line_items=[{"quantity": 1, "price_data": {
                    "currency": "usd", "unit_amount": amount_cents,
                    "product_data": {"name": "TrueAI 3-week pass (50 hours)"}}}],
                idempotency_key=f"checkout-{pass_id}")
        except self._stripe.StripeError as e:
            raise StripeFailure(str(e)) from e
        return Checkout(s.id, s.url)

    def parse_webhook(self, payload: bytes, signature: str) -> WebhookEvent:
        try:
            ev = self._stripe.Webhook.construct_event(payload, signature, self._whsec)
        except (ValueError, self._stripe.SignatureVerificationError) as e:
            raise InvalidSignature from e
        return WebhookEvent(ev["id"], ev["type"], dict(ev["data"]["object"]))

    def refund(self, *, payment_intent_id, amount_cents, idempotency_key) -> str:
        try:
            r = self._stripe.Refund.create(api_key=self._key, payment_intent=payment_intent_id,
                                           amount=amount_cents, idempotency_key=idempotency_key)
        except self._stripe.StripeError as e:
            raise StripeFailure(str(e)) from e
        return r.id

"""Refund = paid minus the AI cost of hours used, never below 0 and never above what was paid."""

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import Settings
from ..db import Clock
from ..errors import ApiError
from ..models import Pass, Payment, Refund
from ..stripe_gateway import StripeFailure, StripeGateway
from .usage import MICRO, Floors, pass_usage


def refund_cents(paid_cents: int, ai_cost_micro_usd: int) -> int:
    """The cost is rounded up to the next cent, so we never refund more than the formula allows."""
    cost_cents = -(-ai_cost_micro_usd // (MICRO // 100))
    return max(0, min(paid_cents, paid_cents - cost_cents))


@dataclass
class Refunds:
    db: Session
    clock: Clock
    stripe: StripeGateway
    settings: Settings

    def quote(self, p: Pass) -> dict:
        floors = Floors(self.settings.min_ai_cost_per_hour_usd, self.settings.min_ai_cost_per_hour_mock_usd)
        usage = pass_usage(self.db, p.id, floors)
        cost, now = usage.cost_micro, self.clock()
        per_hour = {"live": floors.live_usd_per_hour, "mock": floors.mock_usd_per_hour}
        breakdown = {kind: {"seconds": k.seconds, "reported_ai_cost_micro_usd": k.reported_micro,
                            "counted_ai_cost_micro_usd": k.counted_micro, "floor_usd_per_hour": per_hour[kind]}
                     for kind, k in usage.by_kind.items()}
        return {"paid_cents": p.amount_cents, "ai_cost_micro_usd": cost, "breakdown": breakdown,
                "refund_cents": refund_cents(p.amount_cents, cost),
                "pass_open": now < p.expires_at,
                "refund_open_until": (p.expires_at + timedelta(days=self.settings.refund_grace_days)).isoformat(),
                # Leases stop at expiry; a lease issued just before it lasts at most lease_seconds, and a report
                # for that last session is accepted for the same time. After that nothing can be added.
                "final": now >= p.expires_at + timedelta(seconds=self.settings.lease_seconds)}

    def request(self, account_id: str, p: Pass | None) -> dict:
        if p is None:
            raise ApiError(404, "no_pass", "You don't have an open pass to refund.")
        pay = self.db.execute(select(Payment).where(Payment.pass_id == p.id)).scalar_one_or_none()
        if pay is None:
            raise ApiError(404, "no_payment", "We can't find the payment for this pass.")
        q = self.quote(p)
        # Claim the one refund first: the unique pass id stops two requests from both going to Stripe. The pass
        # closes in the same commit, so no lease or usage can land on it after the quote while Stripe is called.
        self.db.add(Refund(pass_id=p.id, account_id=account_id, amount_cents=q["refund_cents"],
                           ai_cost_micro_usd=q["ai_cost_micro_usd"], created_at=self.clock()))
        p.status = "refunded"
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            raise ApiError(409, "already_refunded", "This pass has already been refunded.") from None
        rid = None
        try:
            if q["refund_cents"] > 0:
                rid = self.stripe.refund(payment_intent_id=pay.payment_intent_id, amount_cents=q["refund_cents"],
                                         idempotency_key=f"refund-{p.id}")
        except StripeFailure as e:
            self.db.execute(delete(Refund).where(Refund.pass_id == p.id))  # let them try again
            p.status = "active"
            self.db.commit()
            raise ApiError(502, "refund_unavailable", "The refund didn't go through. Nothing was changed. "
                           "Try again in a few minutes.") from e
        refund = self.db.get(Refund, p.id)
        refund.stripe_refund_id = rid
        pay.refunded_cents, pay.stripe_refund_id = q["refund_cents"], rid
        self.db.commit()
        return {**q, "pass_ended": True}

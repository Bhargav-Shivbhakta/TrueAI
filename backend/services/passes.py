"""The $250 three-week pass: terms text, Stripe Checkout, webhook activation, and the active-pass lookup."""

import hashlib
import math
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import (
    CHECKOUT_LIFETIME_MINUTES,
    MIN_AI_COST_PER_HOUR_MOCK_USD,
    MIN_AI_COST_PER_HOUR_USD,
    PASS_DAYS,
    PASS_HOURS_CAP,
    PASS_PRICE_CENTS,
    PASS_SECONDS_CAP,
    REFUND_GRACE_DAYS,
    STRIPE_CHECKOUT_MINUTES,
    Settings,
)
from ..db import Clock
from ..errors import ApiError
from ..logging_setup import get_logger
from ..models import Account, CredentialLease, Pass, Payment, StripeEvent
from ..security import new_id
from ..stripe_gateway import Checkout, InvalidSignature, StripeFailure, StripeGateway

if TYPE_CHECKING:
    from .refunds import Refunds

TERMS_VERSION = "2026-12-17.2"
PAID_EVENTS = ("checkout.session.completed", "checkout.session.async_payment_succeeded")


def _days(n: int) -> str:
    return f"{n} day{'' if n == 1 else 's'}"


def terms_text(grace_days: int = REFUND_GRACE_DAYS, floor_live: float = MIN_AI_COST_PER_HOUR_USD,
               floor_mock: float = MIN_AI_COST_PER_HOUR_MOCK_USD) -> str:
    price = PASS_PRICE_CENTS / 100
    return (
        f"TrueAI pass: ${price:,.0f}, one time. It gives you up to {PASS_HOURS_CAP} hours of live and mock "
        f"interview time for {PASS_DAYS} days (three weeks), counted from the moment your payment goes through.\n\n"
        "Refunds: you can ask for a refund while your pass is open and for "
        f"{_days(grace_days)} after it ends. You get back what you paid minus the "
        "AI cost of the hours you already used, measured by the usage meter in the app. If you haven't used "
        "anything, you get everything back. For refunds we count at least "
        f"${floor_live:.2f} of AI cost for each hour of live sessions and ${floor_mock:.2f} for each hour of mock "
        "interviews, even if your app reports less. Parts of an hour count in proportion. "
        "If the AI cost is more than you paid, the refund is $0. You never get back more than you paid. "
        "One refund per pass, and your pass ends when it's refunded. After your pass ends no more use can be "
        "added, so the refund amount stops changing.\n\n"
        "Your free 15-minute mock interview doesn't count toward the AI cost. You can see your hours left and "
        "this formula in the app at any time."
    )


def terms_version(grace_days: int = REFUND_GRACE_DAYS, floor_live: float = MIN_AI_COST_PER_HOUR_USD,
                  floor_mock: float = MIN_AI_COST_PER_HOUR_MOCK_USD) -> str:
    """TERMS_VERSION for the default numbers. If a setting changes the text, the version carries a hash of that
    text, so a person who accepted one text can never pay under another."""
    text = terms_text(grace_days, floor_live, floor_mock)
    if text == terms_text():
        return TERMS_VERSION
    return f"{TERMS_VERSION}-{hashlib.sha256(text.encode('utf-8')).hexdigest()[:10]}"


def terms_payload(grace_days: int = REFUND_GRACE_DAYS, floor_live: float = MIN_AI_COST_PER_HOUR_USD,
                  floor_mock: float = MIN_AI_COST_PER_HOUR_MOCK_USD) -> dict:
    return {"version": terms_version(grace_days, floor_live, floor_mock),
            "text": terms_text(grace_days, floor_live, floor_mock),
            "min_ai_cost_per_hour_usd": {"live": floor_live, "mock": floor_mock}, "price_cents": PASS_PRICE_CENTS,
            "hours": PASS_HOURS_CAP, "days": PASS_DAYS, "refund_grace_days": grace_days,
            "refund_formula": "refund = paid - AI cost of hours used (never below 0, never above paid)"}


@dataclass
class Passes:
    db: Session
    settings: Settings
    clock: Clock
    stripe: StripeGateway

    def start_checkout(self, account: Account, accepted_terms_version: str) -> Checkout:
        st = self.settings
        if accepted_terms_version != terms_version(st.refund_grace_days, st.min_ai_cost_per_hour_usd,
                                                   st.min_ai_cost_per_hour_mock_usd):
            raise ApiError(409, "terms_changed", "The pass terms have changed. Read them again before paying.")
        if self.active_pass(account.id) is not None:
            raise ApiError(409, "already_active", "You already have an active pass.")
        self._refuse_while_checkout_open(account.id)
        pass_id = new_id()
        try:
            co = self.stripe.create_checkout(account_id=account.id, pass_id=pass_id, amount_cents=PASS_PRICE_CENTS,
                                             success_url=self.settings.checkout_success_url,
                                             cancel_url=self.settings.checkout_cancel_url,
                                             expires_in_minutes=STRIPE_CHECKOUT_MINUTES)
        except StripeFailure as e:
            raise ApiError(502, "payment_unavailable", "Payments are unavailable right now. Try again soon. "
                           "You haven't been charged.") from e
        self.db.add(Pass(id=pass_id, account_id=account.id, status="pending", checkout_session_id=co.id,
                         amount_cents=PASS_PRICE_CENTS, hours_cap_seconds=PASS_SECONDS_CAP,
                         created_at=self.clock(), terms_version=accepted_terms_version,
                         refund_grace_days=st.refund_grace_days, min_ai_cost_per_hour_usd=st.min_ai_cost_per_hour_usd,
                         min_ai_cost_per_hour_mock_usd=st.min_ai_cost_per_hour_mock_usd))
        self.db.commit()
        return co

    def _refuse_while_checkout_open(self, account_id: str) -> None:
        """One checkout at a time: a pending pass can still be paid for CHECKOUT_LIFETIME_MINUTES, and two paid
        checkouts would be two passes. After that Stripe no longer accepts it, so a new one may start."""
        now = self.clock()
        if self.db.execute(select(Pass.id).where(Pass.account_id == account_id, Pass.status == "processing")
                           .limit(1)).first():
            raise ApiError(409, "payment_processing", "Your last payment is still being confirmed. Your pass "
                           "starts as soon as it is; until then you can't start another checkout.")
        newest = self.db.execute(select(func.max(Pass.created_at)).where(
            Pass.account_id == account_id, Pass.status == "pending")).scalar_one()
        if newest is None:
            return
        left = newest + timedelta(minutes=CHECKOUT_LIFETIME_MINUTES) - now
        if left.total_seconds() > 0:
            minutes = max(1, math.ceil(left.total_seconds() / 60))
            raise ApiError(409, "checkout_pending", "You already started a checkout. Finish paying in the tab you "
                           f"opened, or wait {minutes} minute{'' if minutes == 1 else 's'} and start again.")

    def refuse_deletion_while_money_is_open(self, account_id: str, refunds: "Refunds") -> None:
        """Account deletion would cut the person off from money: a refund they can still ask for, or a payment
        that may still land. Open passes are refused first, by Auth.delete_account (code pass_open)."""
        now = self.clock()
        owed = []
        for p in self.refundable_passes(account_id):
            cents = refunds.quote(p)["refund_cents"]
            if cents > 0:
                owed.append((p, cents))
        if owed:
            p, cents = owed[0]
            closes = p.expires_at + timedelta(days=p.refund_grace_days)
            more = (f" You have {len(owed) - 1} more refundable pass{'' if len(owed) == 2 else 'es'}."
                    if len(owed) > 1 else "")
            raise ApiError(409, "refund_available",
                           f"You can still get a refund of ${cents / 100:,.2f} for your pass until "
                           f"{closes:%B} {closes.day}, {closes.year} (UTC).{more} Ask for your refund first, "
                           "then delete your account.",
                           extra={"refund_cents": cents, "refund_open_until": closes.isoformat()})
        if self.db.execute(select(Pass.id).where(
                Pass.account_id == account_id,
                (Pass.status == "processing")
                | ((Pass.status == "pending")
                   & (Pass.created_at > now - timedelta(minutes=CHECKOUT_LIFETIME_MINUTES)))).limit(1)).first():
            raise ApiError(409, "payment_in_progress", "A payment for a pass is still going through. Wait until it "
                           "is confirmed or has failed, then delete your account. Until then deleting could "
                           "lose track of your money.")

    def active_pass(self, account_id: str) -> Pass | None:
        now = self.clock()
        return self.db.execute(select(Pass).where(
            Pass.account_id == account_id, Pass.status == "active", Pass.expires_at > now)
            .order_by(Pass.activated_at.desc()).limit(1)).scalar_one_or_none()

    def latest_pass(self, account_id: str) -> Pass | None:
        """The newest paid, not-refunded pass, even if it just ended: lets the last session report its time."""
        return self.db.execute(select(Pass).where(Pass.account_id == account_id, Pass.status == "active")
                               .order_by(Pass.activated_at.desc()).limit(1)).scalar_one_or_none()

    def pass_for_report(self, account_id: str, session_id: str) -> Pass | None:
        """The pass a usage report belongs to: the one its session's leases were issued on, if any (even if it
        ended or was refunded), else the newest one. A report for an old pass's session must never be booked on
        a newer pass."""
        leased_on = self.db.execute(select(CredentialLease.pass_id).where(
            CredentialLease.account_id == account_id, CredentialLease.session_id == session_id,
            CredentialLease.pass_id.is_not(None)).order_by(CredentialLease.issued_at.desc()).limit(1)).scalar()
        if leased_on is not None:
            return self.db.get(Pass, leased_on)
        return self.latest_pass(account_id)

    def refundable_passes(self, account_id: str) -> list[Pass]:
        """Every paid, not-refunded pass still inside its refund window, newest first."""
        now = self.clock()
        rows = self.db.execute(select(Pass).where(Pass.account_id == account_id, Pass.status == "active")
                               .order_by(Pass.activated_at.desc())).scalars().all()
        return [p for p in rows if now < p.expires_at + timedelta(days=p.refund_grace_days)]

    def refundable_pass(self, account_id: str, pass_id: str | None = None) -> Pass:
        """The pass a refund can still be asked for: open, or ended less than refund_grace_days ago. The newest
        one unless pass_id names another of this account's passes: a newer pass must not hide an older one whose
        window is still open."""
        if pass_id is None:
            p = self.latest_pass(account_id)
        else:
            p = self.db.execute(select(Pass).where(Pass.id == pass_id, Pass.account_id == account_id,
                                                   Pass.status == "active")).scalar_one_or_none()
        if p is None:
            raise ApiError(404, "no_pass", "You don't have an open pass to refund.")
        days = p.refund_grace_days
        if self.clock() >= p.expires_at + timedelta(days=days):
            raise ApiError(409, "refund_window_over", f"Your pass ended more than {_days(days)} "
                           "ago, so it can no longer be refunded.")
        return p

    def handle_webhook(self, payload: bytes, signature: str) -> str:
        """Returns "activated", "duplicate", "rejected" (wrong amount) or "ignored". 400 for a bad signature."""
        try:
            ev = self.stripe.parse_webhook(payload, signature)
        except InvalidSignature as e:
            raise ApiError(400, "bad_signature", "This request didn't come from Stripe.") from e
        now = self.clock()
        self.db.add(StripeEvent(event_id=ev.id, event_type=ev.type, received_at=now))
        try:
            self.db.flush()
        except IntegrityError:
            self.db.rollback()
            return "duplicate"
        result = "ignored"
        # Card payments arrive as completed+paid; delayed methods as completed+unpaid, then async_payment_succeeded
        # or async_payment_failed. A missing payment_status is not "paid".
        if ev.type in PAID_EVENTS and ev.data.get("payment_status") == "paid":
            result = self._activate(ev.data, now)
        elif ev.type == "checkout.session.completed" and ev.data.get("payment_status") == "unpaid":
            result = self._set_status(ev.data, "pending", "processing")
        elif ev.type == "checkout.session.async_payment_failed":
            result = self._set_status(ev.data, "processing", "failed")
        self.db.commit()  # the event id and the activation commit together: a crash cannot lose one of them
        return result

    def _set_status(self, obj: dict, before: str, after: str) -> str:
        """A delayed payment is 'processing' until Stripe says it succeeded or failed: it keeps the one-checkout
        lock past the page's lifetime, so a second checkout cannot be paid while the bank still pays the first."""
        won = self.db.execute(update(Pass).where(Pass.checkout_session_id == str(obj.get("id") or ""),
                                                 Pass.status == before).values(status=after)).rowcount
        return after if won else "ignored"

    def _activate(self, obj: dict, now) -> str:
        p = self.db.execute(select(Pass).where(Pass.checkout_session_id == obj.get("id"))).scalar_one_or_none()
        if p is None:
            return self._record_orphan(obj, now)
        if p.status not in ("pending", "processing"):
            return "ignored"
        if obj.get("amount_total") != p.amount_cents or str(obj.get("currency", "")).lower() != "usd":
            # Never activate (or later refund against) an amount we did not ask for. Left pending for a human.
            get_logger().warning("stripe_amount_mismatch", extra={"event": "amount_mismatch"})
            return "rejected"
        # Conditional update: two different events for one checkout cannot both activate it.
        won = self.db.execute(update(Pass).where(Pass.id == p.id, Pass.status == p.status).values(
            status="active", activated_at=now, expires_at=now + timedelta(days=PASS_DAYS))).rowcount
        if not won:
            return "ignored"
        self.db.add(Payment(id=new_id(), account_id=p.account_id, pass_id=p.id,
                            checkout_session_id=p.checkout_session_id,
                            payment_intent_id=str(obj.get("payment_intent") or ""),
                            amount_cents=p.amount_cents, currency="usd", paid_at=now))
        return "activated"

    def _record_orphan(self, obj: dict, now) -> str:
        """Paid, but the pass is gone (the account was deleted mid-checkout). Keep the payment record, with no
        account link, and flag it so a person refunds it; never drop money silently."""
        if not obj.get("id") or self.db.execute(select(Payment.id).where(
                Payment.checkout_session_id == obj["id"])).first():
            return "ignored"
        self.db.add(Payment(id=new_id(), account_id=None, pass_id=str(obj.get("client_reference_id") or "")[:32],
                            checkout_session_id=str(obj["id"])[:100],
                            payment_intent_id=str(obj.get("payment_intent") or "")[:100],
                            amount_cents=int(obj.get("amount_total") or 0),
                            currency=str(obj.get("currency") or "")[:3], paid_at=now))
        get_logger().warning("stripe_orphan_payment", extra={"event": "orphan_payment"})
        return "orphaned"

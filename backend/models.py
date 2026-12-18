"""Data model: accounts, payments and hours only. No column here may hold audio, transcripts, resumes,
prompts or answers; tests/test_backend_privacy.py fails if one is added."""

from datetime import datetime

from sqlalchemy import BigInteger, Float, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy import true as sa_true
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, UTCDateTime

ID = String(32)


class Account(Base):
    __tablename__ = "accounts"
    id: Mapped[str] = mapped_column(ID, primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    free_mock_give_backs: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class LoginCode(Base):
    """A one-time sign-in code, stored hashed. Deleted once used or expired."""
    __tablename__ = "login_codes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(254), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    used: Mapped[bool] = mapped_column(default=False)


class AuthSession(Base):
    """A signed-in device. Only the hash of the token is stored."""
    __tablename__ = "auth_sessions"
    id: Mapped[str] = mapped_column(ID, primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Pass(Base):
    __tablename__ = "passes"
    id: Mapped[str] = mapped_column(ID, primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(12))  # pending | processing | failed | active | refunded
    checkout_session_id: Mapped[str] = mapped_column(String(100), unique=True)
    amount_cents: Mapped[int] = mapped_column(Integer)
    hours_cap_seconds: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    activated_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # The refund rules this pass was sold under, fixed when the checkout starts (the terms the person accepted).
    # Refund quotes, refunds and the deletion check read these, never the current settings.
    terms_version: Mapped[str] = mapped_column(String(40))
    refund_grace_days: Mapped[int] = mapped_column(Integer)
    min_ai_cost_per_hour_usd: Mapped[float] = mapped_column(Float)        # live
    min_ai_cost_per_hour_mock_usd: Mapped[float] = mapped_column(Float)


class Payment(Base):
    """Kept after account deletion (tax records). Holds no email and no link to a person but account_id,
    which is set to NULL when the account is deleted."""
    __tablename__ = "payments"
    id: Mapped[str] = mapped_column(ID, primary_key=True)
    account_id: Mapped[str | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), index=True)
    pass_id: Mapped[str] = mapped_column(ID)
    checkout_session_id: Mapped[str] = mapped_column(String(100), unique=True)
    payment_intent_id: Mapped[str] = mapped_column(String(100))
    amount_cents: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="usd")
    paid_at: Mapped[datetime] = mapped_column(UTCDateTime)
    refunded_cents: Mapped[int] = mapped_column(Integer, default=0)
    stripe_refund_id: Mapped[str | None] = mapped_column(String(100))


class StripeEvent(Base):
    """Event ids already handled, so a repeated webhook does nothing."""
    __tablename__ = "stripe_events"
    event_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(100))
    received_at: Mapped[datetime] = mapped_column(UTCDateTime)


class UsageRecord(Base):
    __tablename__ = "usage_records"
    __table_args__ = (UniqueConstraint("account_id", "session_id", name="uq_usage_session"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    pass_id: Mapped[str | None] = mapped_column(ID, index=True)  # NULL for the free mock
    session_id: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(12))  # live | mock | free_mock
    seconds: Mapped[int] = mapped_column(Integer)
    ai_cost_micro_usd: Mapped[int] = mapped_column(BigInteger)  # integer millionths of a dollar: no float drift
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)


class FreeMockClaim(Base):
    """The primary key on account_id is what makes the free mock atomic: a second insert fails."""
    __tablename__ = "free_mock_claims"
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(64))
    minutes: Mapped[int] = mapped_column(Integer)
    claimed_at: Mapped[datetime] = mapped_column(UTCDateTime)


class FreeMockEligibility(Base):
    """Survives account deletion, on purpose: it is how a second free mock is refused. email_key is an HMAC of the
    normalised email under a secret kept outside the database (backend/eligibility.py). No account id, no email."""
    __tablename__ = "free_mock_eligibility"
    email_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)   # the day only (midnight UTC), not the moment
    in_use: Mapped[bool] = mapped_column(default=True, server_default=sa_true())   # False once given back
    give_backs: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # per person, not account


class Refund(Base):
    """The unique pass_id is what allows one refund per pass."""
    __tablename__ = "refunds"
    pass_id: Mapped[str] = mapped_column(ID, primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    amount_cents: Mapped[int] = mapped_column(Integer)
    ai_cost_micro_usd: Mapped[int] = mapped_column(BigInteger)
    stripe_refund_id: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)


class CredentialLease(Base):
    """Who got a provider-credential lease, when, for which session and pass, and how much pass time it debits.
    Nothing else: no session content, no token. This is the server's own usage meter: the hours cap and the
    refund never rest on the app's report alone."""
    __tablename__ = "credential_leases"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    issued_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    pass_id: Mapped[str | None] = mapped_column(ID, index=True)  # NULL for the free mock
    session_id: Mapped[str] = mapped_column(String(64), default="", server_default="")
    kind: Mapped[str] = mapped_column(String(12), default="", server_default="")
    debit_seconds: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class WorkspaceAssignment(Base):
    """Which Anthropic workspace (spend-cap shard) an account uses. Assigned round-robin, then sticky."""
    __tablename__ = "workspace_assignments"
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    shard: Mapped[int] = mapped_column(Integer)


Index("ix_login_codes_created", LoginCode.created_at)

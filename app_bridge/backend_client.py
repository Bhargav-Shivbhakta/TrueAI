"""The one interface between the app and the TrueAI backend (backend/api/routes.py): hours, the pass, its terms,
refund quotes, the free mock interview, usage reports and short-lived provider credentials.

The types below mirror the backend's JSON one to one (seconds, cents, micro-dollars), so nothing is converted
twice. The backend never receives audio, transcripts, answers, resumes or screenshots: only session ids, a kind,
seconds and an AI cost. Two implementations: FakeBackendClient (demo mode and tests, the default) and
HttpBackendClient (app_bridge/backend_http.py).
"""

import datetime as dt
from dataclasses import dataclass, field
from typing import Protocol

from mock_interview.pricing import STT_USD_PER_MINUTE
from mock_interview.quota import FREE_MINUTES, QuotaError, claim_free_session

HOURLY_AI_COST_USD = 3.11            # the demo's AI cost per live hour (docs/ARCHITECTURE.md); the backend measures
FREE_GIVE_BACK_UNDER_SECONDS = 120   # backend/config.py: a free mock under two minutes is given back
KINDS = ("live", "mock", "free_mock")


# ---- what the backend returns -------------------------------------------------------------------------------

@dataclass(frozen=True)
class Account:
    """Who is signed in. The backend has no "who am I" endpoint: the app keeps the address it signed in with."""
    account_id: str
    email: str
    name: str = ""
    verified: bool = True


@dataclass(frozen=True)
class Hours:
    """GET /v1/hours and GET /v1/passes/current."""
    has_pass: bool
    left_seconds: int
    cap_seconds: int
    expires_at: str | None

    @classmethod
    def from_json(cls, d: dict) -> "Hours":
        return cls(bool(d["has_pass"]), int(d["hours_left_seconds"]), int(d["hours_cap_seconds"]), d.get("expires_at"))

    @property
    def hours_left(self) -> float:
        return round(self.left_seconds / 3600, 2)

    @property
    def hours_total(self) -> float:
        return round(self.cap_seconds / 3600, 2)

    @property
    def hours_used(self) -> float:
        return round(max(0, self.cap_seconds - self.left_seconds) / 3600, 2)


@dataclass(frozen=True)
class PassTerms:
    """GET /v1/passes/terms."""
    version: str
    text: str
    price_cents: int
    hours: int
    days: int
    refund_formula: str

    @classmethod
    def from_json(cls, d: dict) -> "PassTerms":
        return cls(str(d["version"]), str(d["text"]), int(d["price_cents"]), int(d["hours"]), int(d["days"]),
                   str(d["refund_formula"]))


@dataclass(frozen=True)
class RefundQuote:
    """GET /v1/refunds/quote: refund = paid - AI cost of the time used, never below 0, never above paid."""
    paid_cents: int
    ai_cost_micro_usd: int
    refund_cents: int

    @classmethod
    def from_json(cls, d: dict) -> "RefundQuote":
        return cls(int(d["paid_cents"]), int(d["ai_cost_micro_usd"]), int(d["refund_cents"]))


@dataclass(frozen=True)
class FreeMockStatus:
    """GET /v1/free-mock."""
    available: bool
    minutes: int
    used: bool

    @classmethod
    def from_json(cls, d: dict) -> "FreeMockStatus":
        return cls(bool(d["available"]), int(d["minutes"]), bool(d["used"]))


@dataclass(frozen=True)
class FreeMockFinish:
    """POST /v1/free-mock/finish."""
    given_back: bool
    message: str

    @classmethod
    def from_json(cls, d: dict) -> "FreeMockFinish":
        return cls(bool(d["given_back"]), str(d["message"]))


@dataclass(frozen=True)
class UsageReport:
    """POST /v1/usage: whether this session id was new, and the hours after it."""
    recorded: bool
    session_id: str
    hours: Hours

    @classmethod
    def from_json(cls, d: dict) -> "UsageReport":
        return cls(bool(d["recorded"]), str(d["session_id"]), Hours.from_json(d))


@dataclass(frozen=True)
class ProviderCredential:
    provider: str
    token: str
    expires_in_seconds: int
    details: dict = field(default_factory=dict)


@dataclass(frozen=True)
class SessionCredentials:
    """POST /v1/session/credentials. A lease: ask again after `renew_after_seconds` (each lease is billed time);
    the session may run at most `max_seconds`. Kept in memory only, never on disk."""
    session_id: str
    max_seconds: int
    lease_seconds: int
    renew_after_seconds: int
    expires_at: str
    credentials: tuple[ProviderCredential, ...]

    @classmethod
    def from_json(cls, d: dict) -> "SessionCredentials":
        creds = tuple(ProviderCredential(str(c["provider"]), str(c["token"]), int(c["expires_in_seconds"]),
                                         dict(c.get("details") or {})) for c in d["credentials"])
        return cls(str(d["session_id"]), int(d["max_seconds"]), int(d["lease_seconds"]),
                   int(d["renew_after_seconds"]), str(d["expires_at"]), creds)

    def token(self, provider: str) -> str:
        return next((c.token for c in self.credentials if c.provider == provider), "")


# ---- errors ---------------------------------------------------------------------------------------------------

class BackendUnavailable(RuntimeError):
    """The backend could not be reached (network, timeout, 5xx). The message says what the user can do."""


class BackendRefused(RuntimeError):
    """The backend answered with a 4xx. `code` is the backend's; `message` is its plain-language text."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


class FreeMockUnavailable(QuotaError):
    """The free mock can't be claimed (used already, not verified, too long). A QuotaError, so the UI says why."""


UNREACHABLE = "We could not reach TrueAI. Your hours are safe; check your connection and try again."


class BackendClient(Protocol):
    def account(self) -> Account: ...
    def hours(self) -> Hours: ...
    def current_pass(self) -> Hours: ...
    def terms(self) -> PassTerms: ...
    def refund_quote(self) -> RefundQuote | None:
        """None when there is no open pass to refund (the backend's 404 no_pass)."""
        ...
    def free_mock_status(self) -> FreeMockStatus: ...
    def claim_free_mock(self, session_id: str, minutes: int = FREE_MINUTES) -> None:
        """Raises FreeMockUnavailable with the reason."""
        ...
    def finish_free_mock(self, session_id: str, seconds_used: int) -> FreeMockFinish: ...
    def report_usage(self, session_id: str, kind: str, seconds: int, ai_cost_usd: float) -> UsageReport:
        """kind is "live", "mock" or "free_mock". Idempotent per session id."""
        ...
    def session_credentials(self, session_id: str, kind: str) -> SessionCredentials: ...


def refund_formula(paid_usd: float) -> str:
    return (f"Refund = what you paid (${paid_usd:,.0f}) minus the AI cost of the time you used. "
            "Never below $0, never more than you paid.")


def _floor_cost_usd(seconds: int) -> float:
    """The backend raises every report to at least the speech-to-text cost of its time (services/usage.py)."""
    return seconds / 60 * STT_USD_PER_MINUTE


@dataclass
class FakeBackendClient:
    """In-memory stand-in that follows the backend's rules. Defaults match the approved screens: a $250 pass with
    38.5 of 50 hours left. `has_pass=False` is the state before buying."""
    email: str = "alex@example.com"
    name: str = "Alex"
    hours_total: float = 50.0
    hours_used: float = 11.5
    pass_ends: str | None = "2027-01-07"
    paid_usd: float = 250.0
    has_pass: bool = True
    verified: bool = True
    free_used: bool = False
    unreachable: bool = False
    lease_seconds: int = 900
    renew_after_seconds: int = 300
    reports: list[tuple[str, int, str, float]] = field(default_factory=list)   # (session id, seconds, kind, cost)
    leases: list[tuple[str, str]] = field(default_factory=list)                # (session id, kind)
    ai_cost_usd: float | None = None
    _claims: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.ai_cost_usd is None:
            self.ai_cost_usd = round(self.hours_used * HOURLY_AI_COST_USD, 2)

    def _check(self) -> None:
        if self.unreachable:
            raise BackendUnavailable(UNREACHABLE)

    def account(self) -> Account:
        self._check()
        return Account("demo-account", self.email, self.name, self.verified)

    def hours(self) -> Hours:
        self._check()
        if not self.has_pass:
            return Hours(False, 0, 0, None)
        cap = round(self.hours_total * 3600)
        return Hours(True, max(0, cap - round(self.hours_used * 3600)), cap, f"{self.pass_ends}T00:00:00+00:00")

    def current_pass(self) -> Hours:
        return self.hours()

    def terms(self) -> PassTerms:
        self._check()
        return PassTerms("demo", f"TrueAI pass: ${self.paid_usd:,.0f}, one time. Up to {self.hours_total:g} hours of "
                         "live and mock interview time for 21 days.", round(self.paid_usd * 100),
                         round(self.hours_total), 21,
                         "refund = paid - AI cost of hours used (never below 0, never above paid)")

    def refund_quote(self) -> RefundQuote | None:
        self._check()
        if not self.has_pass:
            return None
        paid = round(self.paid_usd * 100)
        cost_micro = round(self.ai_cost_usd * 1_000_000)
        cost_cents = -(-cost_micro // 10_000)
        return RefundQuote(paid, cost_micro, max(0, min(paid, paid - cost_cents)))

    # -- the free mock (the same rules as backend/services/free_mock.py) --
    def is_verified(self, account_id: str) -> bool:
        return self.verified

    def free_session_used(self, account_id: str = "demo-account") -> bool:
        return account_id in self._claims or self.free_used

    def try_claim_free_session(self, account_id: str, session_id: str, minutes: int) -> bool:
        if self.free_session_used(account_id):
            return False
        self._claims[account_id] = (session_id, minutes)
        return True

    def release_free_session(self, account_id: str, session_id: str) -> None:
        if self._claims.get(account_id, ("",))[0] == session_id:
            del self._claims[account_id]

    def free_mock_status(self) -> FreeMockStatus:
        self._check()
        used = self.free_session_used()
        return FreeMockStatus(not used, FREE_MINUTES, used)

    def claim_free_mock(self, session_id: str, minutes: int = FREE_MINUTES) -> None:
        self._check()
        try:
            claim_free_session(self, "demo-account", session_id, minutes)
        except QuotaError as e:
            raise FreeMockUnavailable(str(e)) from None

    def finish_free_mock(self, session_id: str, seconds_used: int) -> FreeMockFinish:
        self._check()
        if self._claims.get("demo-account", ("",))[0] != session_id:
            raise BackendRefused(404, "no_free_mock", "There's no free mock interview in progress to finish.")
        if seconds_used < FREE_GIVE_BACK_UNDER_SECONDS:
            self.release_free_session("demo-account", session_id)
            return FreeMockFinish(True, "That was under 2 minutes, so your free mock interview is back.")
        return FreeMockFinish(False, "Your free mock interview is used.")

    # -- usage and credentials --
    def report_usage(self, session_id: str, kind: str, seconds: int, ai_cost_usd: float) -> UsageReport:
        self._check()
        if kind not in KINDS:
            raise ValueError(f"Unknown session kind {kind!r}.")
        if any(r[0] == session_id for r in self.reports):
            return UsageReport(False, session_id, self.hours())
        if kind == "free_mock" and self._claims.get("demo-account", ("",))[0] != session_id:
            raise BackendRefused(409, "not_free_mock", "That session isn't your free mock interview, so it can't be "
                                 "recorded as free.")
        if kind != "free_mock" and not self.has_pass:
            raise BackendRefused(402, "no_pass", "You don't have a pass to record this time against.")
        seconds = max(0, int(seconds))
        cost = max(float(ai_cost_usd), _floor_cost_usd(seconds))
        self.reports.append((session_id, seconds, kind, cost))
        if kind != "free_mock":   # live sessions and paid mock interviews both count toward the 50 hours
            self.hours_used += seconds / 3600
            self.ai_cost_usd = round(self.ai_cost_usd + cost, 6)
        return UsageReport(True, session_id, self.hours())

    def session_credentials(self, session_id: str, kind: str) -> SessionCredentials:
        self._check()
        if kind == "free_mock":
            if self._claims.get("demo-account", ("",))[0] != session_id:
                raise BackendRefused(403, "no_free_mock", "Start your free mock interview first, then ask again.")
            max_s = FREE_MINUTES * 60
        else:
            h = self.hours()
            if not h.has_pass:
                raise BackendRefused(402, "no_pass", "You don't have an active pass. Buy one to start a session.")
            if h.left_seconds <= 0:
                raise BackendRefused(402, "hours_used", "You've used all 50 hours on this pass. It can't start new "
                                     "sessions.")
            max_s = h.left_seconds
        self.leases.append((session_id, kind))
        expires = dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=self.lease_seconds)
        return SessionCredentials(session_id, max_s, self.lease_seconds, self.renew_after_seconds,
                                  expires.isoformat(), (ProviderCredential("deepgram", "", self.lease_seconds),))

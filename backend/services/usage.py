"""Usage meter: hours used per pass, the 50-hour cap, and idempotent per-session reports."""

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from mock_interview.pricing import STT_USD_PER_MINUTE

from ..db import Clock
from ..errors import ApiError
from ..models import CredentialLease, Pass, UsageRecord

MICRO = 1_000_000


def to_micro(usd: float) -> int:
    return round(usd * MICRO)


def min_cost_micro(seconds: int) -> int:
    """Lowest believable AI cost for this much time: speech-to-text alone runs for the whole session.
    Reports below it are raised to it, so a modified app can't shrink the cost to inflate a refund."""
    return round(seconds / 60 * STT_USD_PER_MINUTE * MICRO)


@dataclass
class HoursLeft:
    cap_seconds: int
    used_seconds: int

    @property
    def left_seconds(self) -> int:
        return max(0, self.cap_seconds - self.used_seconds)


def leased_seconds_by_session(db: Session, pass_id: str) -> dict[str, int]:
    """Pass time the server itself handed out, per session: the union of each lease's debit window, so a
    renewal that overlaps the previous lease is not counted twice."""
    rows = db.execute(select(CredentialLease.session_id, CredentialLease.issued_at, CredentialLease.debit_seconds)
                      .where(CredentialLease.pass_id == pass_id)
                      .order_by(CredentialLease.session_id, CredentialLease.issued_at)).all()
    out: dict[str, int] = {}
    ends: dict[str, object] = {}
    for sid, start, debit in rows:
        stop, end = start + timedelta(seconds=debit), ends.get(sid)
        add = debit if end is None or start >= end else max(0, int((stop - end).total_seconds()))
        out[sid] = out.get(sid, 0) + add
        ends[sid] = stop if end is None else max(end, stop)
    return out


@dataclass
class PassUsage:
    seconds: int
    cost_micro: int


def pass_usage(db: Session, pass_id: str) -> PassUsage:
    """Per session: the larger of what the app reported and what the server leased, and the cost never below
    the speech-to-text floor for that time. A modified app that never reports, reports zero, or uses a fresh
    session id per lease still pays for every lease it took."""
    reported = {sid: (s, c) for sid, s, c in db.execute(
        select(UsageRecord.session_id, UsageRecord.seconds, UsageRecord.ai_cost_micro_usd)
        .where(UsageRecord.pass_id == pass_id)).all()}
    leased = leased_seconds_by_session(db, pass_id)
    seconds = cost = 0
    for sid in reported.keys() | leased.keys():
        rs, rc = reported.get(sid, (0, 0))
        s = max(rs, leased.get(sid, 0))
        seconds += s
        cost += max(rc, min_cost_micro(s))
    return PassUsage(seconds, cost)


def used_seconds(db: Session, pass_id: str) -> int:
    return pass_usage(db, pass_id).seconds


def used_cost_micro(db: Session, pass_id: str) -> int:
    return pass_usage(db, pass_id).cost_micro


def hours_left(db: Session, p: Pass) -> HoursLeft:
    return HoursLeft(p.hours_cap_seconds, used_seconds(db, p.id))


def require_hours(db: Session, p: Pass | None) -> HoursLeft:
    """Used before a session starts. Plain-language reasons for every way it can fail."""
    if p is None:
        raise ApiError(402, "no_pass", "You don't have an active pass. Buy one to start a session.")
    h = hours_left(db, p)
    if h.left_seconds <= 0:
        raise ApiError(402, "hours_used", "You've used all 50 hours on this pass. "
                       "It can't start new sessions.")
    return h


@dataclass
class Usage:
    db: Session
    clock: Clock

    def report(self, account_id: str, p: Pass | None, session_id: str, kind: str, seconds: int,
               ai_cost_usd: float) -> tuple[UsageRecord, bool]:
        """Record one finished session. Returns (record, is_new). A repeated session id changes nothing."""
        existing = self._find(account_id, session_id)
        if existing:
            return existing, False
        if kind != "free_mock" and p is None:
            raise ApiError(402, "no_pass", "You don't have a pass to record this time against.")
        rec = UsageRecord(account_id=account_id, pass_id=None if kind == "free_mock" else p.id,
                          session_id=session_id, kind=kind, seconds=seconds,
                          ai_cost_micro_usd=max(to_micro(ai_cost_usd), min_cost_micro(seconds)),
                          created_at=self.clock())
        self.db.add(rec)
        try:
            self.db.commit()
        except IntegrityError:  # the same report arrived twice at once
            self.db.rollback()
            return self._find(account_id, session_id), False
        return rec, True

    def _find(self, account_id: str, session_id: str) -> UsageRecord | None:
        return self.db.execute(select(UsageRecord).where(
            UsageRecord.account_id == account_id, UsageRecord.session_id == session_id)).scalar_one_or_none()

"""The free 15-minute mock, as a database-backed QuotaStore (mock_interview.quota.QuotaStore)."""

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from mock_interview.quota import FREE_MINUTES, QuotaError, claim_free_session

from ..config import FREE_GIVE_BACK_UNDER_SECONDS
from ..db import Clock
from ..errors import ApiError
from ..models import Account, FreeMockClaim


class DbQuotaStore:
    """Each call uses its own short session, so it is safe from many threads. The claim is one INSERT whose
    primary key is the account id: the database lets exactly one of two simultaneous claims through."""

    def __init__(self, factory: sessionmaker[Session], clock: Clock):
        self._factory, self._clock = factory, clock

    def is_verified(self, account_id: str) -> bool:
        with self._factory() as db:
            a = db.get(Account, account_id)
            return a is not None and a.verified_at is not None

    def free_session_used(self, account_id: str) -> bool:
        with self._factory() as db:
            return db.get(FreeMockClaim, account_id) is not None

    def try_claim_free_session(self, account_id: str, session_id: str, minutes: int) -> bool:
        with self._factory() as db:
            db.add(FreeMockClaim(account_id=account_id, session_id=session_id, minutes=minutes,
                                 claimed_at=self._clock()))
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                return False
            return True

    def release_free_session(self, account_id: str, session_id: str) -> None:
        with self._factory() as db:
            db.execute(delete(FreeMockClaim).where(FreeMockClaim.account_id == account_id,
                                                   FreeMockClaim.session_id == session_id))
            db.commit()

    def get_claim(self, account_id: str) -> FreeMockClaim | None:
        with self._factory() as db:
            return db.get(FreeMockClaim, account_id)

    def claim_session_id(self, account_id: str) -> str | None:
        with self._factory() as db:
            return db.execute(select(FreeMockClaim.session_id)
                              .where(FreeMockClaim.account_id == account_id)).scalar_one_or_none()


@dataclass
class FreeMock:
    store: DbQuotaStore

    def claim(self, account_id: str, session_id: str, minutes: int = FREE_MINUTES) -> None:
        try:
            claim_free_session(self.store, account_id, session_id, minutes)
        except QuotaError as e:
            raise ApiError(409, "free_mock_unavailable", str(e)) from e

    def finish(self, account_id: str, session_id: str, seconds_used: int) -> bool:
        """Returns True if the free mock was given back (under 2 minutes used)."""
        if self.store.claim_session_id(account_id) != session_id:
            raise ApiError(404, "no_free_mock", "There's no free mock interview in progress to finish.")
        if seconds_used < FREE_GIVE_BACK_UNDER_SECONDS:
            self.store.release_free_session(account_id, session_id)
            return True
        return False

    def seconds_left(self, account_id: str, session_id: str, now) -> int:
        """Provider leases for the free mock only while its minutes last, counted from the claim. Without this
        a claim, once made, unlocked free leases for ever."""
        c = self.store.get_claim(account_id)
        if c is None or c.session_id != session_id:
            raise ApiError(403, "no_free_mock", "Start your free mock interview first, then ask again.")
        left = int((c.claimed_at + timedelta(minutes=c.minutes) - now).total_seconds())
        if left <= 0:
            raise ApiError(403, "free_mock_over", f"Your free {c.minutes}-minute mock interview has ended. "
                           "Buy a pass to keep practising.")
        return left

    def status(self, account_id: str) -> dict:
        used = self.store.free_session_used(account_id)
        return {"available": not used, "minutes": FREE_MINUTES, "used": used}

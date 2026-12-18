"""The free 15-minute mock, as a database-backed QuotaStore (mock_interview.quota.QuotaStore)."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from mock_interview.quota import FREE_MINUTES, QuotaError, claim_free_session

from ..config import FREE_GIVE_BACK_UNDER_SECONDS, MAX_FREE_GIVE_BACKS
from ..db import Clock
from ..eligibility import eligibility_key
from ..errors import ApiError
from ..models import Account, CredentialLease, FreeMockClaim, FreeMockEligibility


def _day(t: datetime) -> datetime:
    """Only the day is kept with a person's code, so it cannot be matched to the moment of a claim or a lease."""
    return t.replace(hour=0, minute=0, second=0, microsecond=0)


class DbQuotaStore:
    """Each call uses its own short session, so it is safe from many threads. The claim and the eligibility code
    go in together in one commit; the primary keys (account id, and the code of the email) let the database let
    exactly one of two simultaneous claims through, even from two addresses of the same person."""

    def __init__(self, factory: sessionmaker[Session], clock: Clock, eligibility_secret: bytes):
        self._factory, self._clock, self._secret = factory, clock, eligibility_secret

    def _code(self, db: Session, account_id: str) -> str | None:
        email = db.execute(select(Account.email).where(Account.id == account_id)).scalar_one_or_none()
        return None if email is None else eligibility_key(self._secret, email)

    def is_verified(self, account_id: str) -> bool:
        with self._factory() as db:
            a = db.get(Account, account_id)
            return a is not None and a.verified_at is not None

    def free_session_used(self, account_id: str) -> bool:
        with self._factory() as db:
            if db.get(FreeMockClaim, account_id) is not None:
                return True
            code = self._code(db, account_id)
            row = None if code is None else db.get(FreeMockEligibility, code)
            return row is not None and row.in_use

    def try_claim_free_session(self, account_id: str, session_id: str, minutes: int) -> bool:
        """The claim and the person's code in one commit. A code that was given back is taken again by a
        conditional UPDATE, so two accounts of one person still cannot both win."""
        with self._factory() as db:
            code = self._code(db, account_id)
            if code is None:
                return False
            now = self._clock()
            try:
                db.add(FreeMockClaim(account_id=account_id, session_id=session_id, minutes=minutes,
                                     claimed_at=now))
                db.flush()
                retaken = db.execute(update(FreeMockEligibility).where(
                    FreeMockEligibility.email_key == code, FreeMockEligibility.in_use.is_(False))
                    .values(in_use=True)).rowcount
                if not retaken:
                    db.add(FreeMockEligibility(email_key=code, created_at=_day(now), in_use=True, give_backs=0))
                db.commit()
            except IntegrityError:
                db.rollback()
                return False
            return True

    def _release(self, db: Session, account_id: str, session_id: str, *, count: bool) -> int:
        """Delete this account's claim and mark the person's code free again. Only the claim's owner frees the
        code. With count, the give-back is counted on the code, which outlives the account, and refused once the
        person has had MAX_FREE_GIVE_BACKS: deleting the account and signing up again does not reset it."""
        code = self._code(db, account_id)
        if code is None:
            return 0
        released = db.execute(delete(FreeMockClaim).where(
            FreeMockClaim.account_id == account_id, FreeMockClaim.session_id == session_id)).rowcount
        if not released:
            return 0
        cond = [FreeMockEligibility.email_key == code, FreeMockEligibility.in_use.is_(True)]
        values: dict = {"in_use": False}
        if count:
            cond.append(FreeMockEligibility.give_backs < MAX_FREE_GIVE_BACKS)
            values["give_backs"] = FreeMockEligibility.give_backs + 1
        return db.execute(update(FreeMockEligibility).where(*cond).values(**values)).rowcount

    def release_free_session(self, account_id: str, session_id: str) -> None:
        with self._factory() as db:
            if self._release(db, account_id, session_id, count=False):
                db.commit()
            else:
                db.rollback()

    def first_lease_at(self, account_id: str, session_id: str):
        with self._factory() as db:
            return db.execute(select(func.min(CredentialLease.issued_at)).where(
                CredentialLease.account_id == account_id, CredentialLease.session_id == session_id,
                CredentialLease.kind == "free_mock")).scalar_one()

    def try_give_back(self, account_id: str, session_id: str) -> bool:
        """Release the claim and count the give-back in one transaction; False once the allowance is used."""
        with self._factory() as db:
            counted = db.execute(update(Account).where(
                Account.id == account_id, Account.free_mock_give_backs < MAX_FREE_GIVE_BACKS)
                .values(free_mock_give_backs=Account.free_mock_give_backs + 1)).rowcount
            released = counted and self._release(db, account_id, session_id, count=True)
            if not released:
                db.rollback()
                return False
            db.commit()
            return True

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
    clock: Clock

    def claim(self, account_id: str, session_id: str, minutes: int = FREE_MINUTES) -> None:
        try:
            claim_free_session(self.store, account_id, session_id, minutes)
        except QuotaError as e:
            raise ApiError(409, "free_mock_unavailable", str(e)) from e

    def finish(self, account_id: str, session_id: str, seconds_used: int) -> bool:
        """Returns True if the free mock was given back (under 2 minutes used)."""
        if self.store.claim_session_id(account_id) != session_id:
            raise ApiError(404, "no_free_mock", "There's no free mock interview in progress to finish.")
        if seconds_used >= FREE_GIVE_BACK_UNDER_SECONDS:
            return False
        # The app's number alone is not enough: if the server issued provider keys for this session more than
        # two minutes ago, it ran at least that long, whatever the app says.
        first = self.store.first_lease_at(account_id, session_id)
        if first is not None and (self.clock() - first).total_seconds() >= FREE_GIVE_BACK_UNDER_SECONDS:
            return False
        return self.store.try_give_back(account_id, session_id)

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

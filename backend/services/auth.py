"""Email sign-in with a one-time code, opaque session tokens, sign out and account deletion."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import Settings
from ..db import Clock
from ..emailer import EmailSender
from ..errors import ApiError, retry_later
from ..models import Account, AuthSession, LoginCode, Pass, Payment
from ..security import hash_code, hash_token, new_code, new_id, new_token, same

MAX_CODES_PER_HOUR = 5
MIN_SECONDS_BETWEEN_CODES = 30
MAX_WRONG_TRIES = 5
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,189}\.[^@\s.]{2,}$")
# One reply whenever there is no live code for the address: never asked, expired, used, or an address with no
# account. It must not tell an unknown address from a known one.
NO_LIVE_CODE = ("That code isn't valid any more, or it went to a different address. Ask for a new code.")


def _no_live_code() -> ApiError:
    return ApiError(401, "bad_code", NO_LIVE_CODE, extra={"tries_left": 0, "expired": True})


def _wrong_code(tries_left: int) -> ApiError:
    msg = (f"That code didn't work. You have {tries_left} {'try' if tries_left == 1 else 'tries'} left."
           if tries_left else "That code didn't work, and that was the last try. Ask for a new code.")
    return ApiError(401, "bad_code", msg, extra={"tries_left": tries_left, "expired": False})


def normalize_email(email: str) -> str:
    e = email.strip().lower()
    if not EMAIL_RE.match(e) or len(e) > 254:
        raise ApiError(422, "bad_email", "That doesn't look like an email address. Check it and try again.")
    return e


@dataclass
class Auth:
    db: Session
    settings: Settings
    clock: Clock
    email: EmailSender

    def request_code(self, raw_email: str) -> None:
        email = normalize_email(raw_email)
        now = self.clock()
        recent = self.db.execute(select(LoginCode.created_at).where(
            LoginCode.email == email, LoginCode.created_at > now - timedelta(hours=1))).scalars().all()
        wait = 0.0
        if recent:
            wait = (max(recent) + timedelta(seconds=MIN_SECONDS_BETWEEN_CODES) - now).total_seconds()
        if len(recent) >= MAX_CODES_PER_HOUR:   # until enough of them are over an hour old
            oldest_to_drop = sorted(recent)[len(recent) - MAX_CODES_PER_HOUR]
            wait = max(wait, (oldest_to_drop + timedelta(hours=1) - now).total_seconds())
        if wait > 0:
            raise retry_later("too_many_codes", "Too many codes requested. Wait a few minutes, then try again.",
                              wait)
        code = new_code()
        self.db.execute(delete(LoginCode).where(LoginCode.email == email, LoginCode.expires_at < now))
        # Any code older than the rate-limit window is expired and no longer counted: drop it, whoever it was for,
        # so addresses that never finished signing in are not kept.
        self.db.execute(delete(LoginCode).where(LoginCode.created_at < now - max(
            timedelta(hours=1), timedelta(seconds=self.settings.code_ttl_seconds))))
        self.db.add(LoginCode(email=email, code_hash=hash_code(self.settings.secret_key, email, code),
                              created_at=now, expires_at=now + timedelta(seconds=self.settings.code_ttl_seconds)))
        self.db.commit()
        self.email.send_login_code(email, code)

    def verify_code(self, raw_email: str, code: str) -> tuple[str, Account]:
        email, now = normalize_email(raw_email), self.clock()
        row = self.db.execute(select(LoginCode).where(
            LoginCode.email == email, LoginCode.used.is_(False), LoginCode.expires_at > now)
            .order_by(LoginCode.id.desc()).limit(1)).scalar_one_or_none()
        if row is None:
            raise _no_live_code()
        # Count the try first, in one conditional UPDATE, so parallel guesses cannot exceed the limit.
        counted = self.db.execute(update(LoginCode).where(
            LoginCode.id == row.id, LoginCode.used.is_(False), LoginCode.attempts < MAX_WRONG_TRIES)
            .values(attempts=LoginCode.attempts + 1)).rowcount
        self.db.commit()
        if not counted:
            raise ApiError(429, "too_many_tries", "Too many wrong tries. Ask for a new code.",
                           extra={"tries_left": 0, "expired": False})
        if not same(row.code_hash, hash_code(self.settings.secret_key, email, code)):
            # Read the count back: parallel guesses may have used tries since this one was counted.
            attempts = self.db.execute(select(LoginCode.attempts).where(LoginCode.id == row.id)).scalar()
            raise _wrong_code(max(0, MAX_WRONG_TRIES - (attempts if attempts is not None else MAX_WRONG_TRIES)))
        used = self.db.execute(update(LoginCode).where(LoginCode.id == row.id, LoginCode.used.is_(False))
                               .values(used=True)).rowcount
        if not used:
            raise _no_live_code()
        account = self._get_or_create_account(email, now)
        token = new_token()
        self.db.add(AuthSession(id=new_id(), account_id=account.id, token_hash=hash_token(token), created_at=now,
                                expires_at=now + timedelta(days=self.settings.session_days)))
        self.db.execute(delete(LoginCode).where(LoginCode.email == email))
        self.db.commit()
        return token, account

    def _get_or_create_account(self, email: str, now) -> Account:
        acct = self.db.execute(select(Account).where(Account.email == email)).scalar_one_or_none()
        if acct is None:
            acct = Account(id=new_id(), email=email, created_at=now, verified_at=now)
            self.db.add(acct)
            try:
                self.db.flush()
            except IntegrityError:  # two first sign-ins at once: use the one that won
                self.db.rollback()
                acct = self.db.execute(select(Account).where(Account.email == email)).scalar_one()
        elif acct.verified_at is None:
            acct.verified_at = now
        return acct

    def account_for_token(self, token: str) -> Account:
        now = self.clock()
        row = self.db.execute(select(Account, AuthSession).join(AuthSession, AuthSession.account_id == Account.id)
                              .where(AuthSession.token_hash == hash_token(token))).first()
        if row is None or row[1].revoked_at is not None or row[1].expires_at <= now:
            raise ApiError(401, "signed_out", "You're signed out. Sign in again to continue.")
        return row[0]

    def sign_out(self, token: str) -> None:
        self.db.execute(update(AuthSession).where(AuthSession.token_hash == hash_token(token),
                                                  AuthSession.revoked_at.is_(None)).values(revoked_at=self.clock()))
        self.db.commit()

    def sign_out_everywhere(self, account_id: str) -> None:
        self.db.execute(update(AuthSession).where(AuthSession.account_id == account_id,
                                                  AuthSession.revoked_at.is_(None)).values(revoked_at=self.clock()))
        self.db.commit()

    def delete_account(self, account: Account, also_refuse: Callable[[], None] | None = None) -> None:
        """Remove everything about the person. Payment rows stay for tax law, with the account link cut.
        Not while a pass is open: deleting would cut off the refund they are owed, so they ask for it first."""
        if self.db.execute(select(Pass.id).where(Pass.account_id == account.id, Pass.status == "active",
                                                 Pass.expires_at > self.clock()).limit(1)).first():
            raise ApiError(409, "pass_open", "You still have an open pass. Ask for your refund first (it ends "
                           "the pass and shows you the amount), then delete your account.")
        if also_refuse is not None:
            also_refuse()  # raises while a refund can still be asked for or a payment is still going through
        self.db.execute(update(Payment).where(Payment.account_id == account.id).values(account_id=None))
        self.db.execute(delete(LoginCode).where(LoginCode.email == account.email))
        self.db.execute(delete(Account).where(Account.id == account.id))  # cascades to sessions, passes, usage...
        self.db.commit()


def count_accounts(db: Session) -> int:  # used by tests and health checks
    return db.execute(select(func.count()).select_from(Account)).scalar_one()

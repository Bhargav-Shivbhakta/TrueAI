"""Issuing provider-credential leases: rate limits, workspace assignment, and the lease log (user id + time)."""

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import Settings
from ..credentials import CredentialMinter, LeaseRequest, ProviderCredentials
from ..db import Clock
from ..errors import ApiError
from ..logging_setup import get_logger
from ..models import CredentialLease, WorkspaceAssignment


@dataclass
class Leases:
    db: Session
    settings: Settings
    clock: Clock
    minter: CredentialMinter

    def issue(self, account_id: str, session_id: str, kind: str = "",
              pass_id: str | None = None) -> tuple[list[ProviderCredentials], LeaseRequest]:
        now = self.clock()
        self._check_rate(account_id, now)
        req = LeaseRequest(account_id, session_id, self._shard(account_id), now, self.settings.lease_seconds,
                           self.settings.deepgram_ttl_seconds)
        try:
            creds = self.minter.mint(req)
        except NotImplementedError as e:
            raise ApiError(503, "keys_unavailable", "Live and mock sessions aren't available yet. "
                           "Try again later.") from e
        except Exception as e:  # a provider is down or refused: say so plainly, log nothing about the user
            get_logger().warning("lease_mint_failed", extra={"event": type(e).__name__})
            raise ApiError(503, "provider_unavailable", "We couldn't reach the speech or AI service. "
                           "Try again in a minute.") from None
        self.db.add(CredentialLease(account_id=account_id, issued_at=now, pass_id=pass_id, session_id=session_id,
                                    kind=kind, debit_seconds=self.settings.lease_debit_seconds if pass_id else 0))
        self.db.commit()
        return creds, req

    def _check_rate(self, account_id: str, now) -> None:
        def count_since(delta):
            return self.db.execute(select(func.count()).select_from(CredentialLease).where(
                CredentialLease.account_id == account_id, CredentialLease.issued_at > now - delta)).scalar_one()
        if count_since(timedelta(minutes=1)) >= self.settings.max_leases_per_minute:
            raise ApiError(429, "too_many_leases", "Too many session requests in a row. Wait a minute, then try again.")
        if count_since(timedelta(days=1)) >= self.settings.max_leases_per_day:
            raise ApiError(429, "daily_lease_limit", "You've reached today's limit for starting and renewing sessions. "
                           "It resets within 24 hours. Contact support if this looks wrong.")

    def _shard(self, account_id: str) -> int:
        row = self.db.get(WorkspaceAssignment, account_id)
        if row:
            return row.shard
        n = self.db.execute(select(func.count()).select_from(WorkspaceAssignment)).scalar_one()
        self.db.add(WorkspaceAssignment(account_id=account_id, shard=n % max(1, self.minter.shards)))
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
        return self.db.get(WorkspaceAssignment, account_id).shard

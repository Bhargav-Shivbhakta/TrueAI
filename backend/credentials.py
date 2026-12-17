"""Short-lived provider credentials, minted per lease. No long-lived provider key ever reaches the client.

A lease lasts about 5 minutes. The app renews it while a session is live and hours remain; refusing to issue
the next lease is how the hour cap and revocation are enforced. The app talks to the providers directly.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class LeaseRequest:
    account_id: str
    session_id: str
    shard: int            # which Anthropic workspace this account uses (0 .. shards-1)
    now: datetime
    lease_seconds: int
    deepgram_ttl_seconds: int


@dataclass(frozen=True)
class ProviderCredentials:
    provider: str          # "deepgram" | "anthropic" | "bedrock"
    token: str             # a short-lived token or JWT. Never a long-lived key.
    expires_in_seconds: int
    details: dict = field(default_factory=dict)  # how to use it (rule ids, headers, flags); no secrets beyond token


class CredentialMinter(Protocol):
    shards: int            # number of Anthropic workspaces to spread accounts over

    def mint(self, req: LeaseRequest) -> list[ProviderCredentials]: ...


class FakeCredentialMinter:
    shards = 1

    def __init__(self):
        self.minted: list[str] = []
        self.requests: list[LeaseRequest] = []

    def mint(self, req: LeaseRequest) -> list[ProviderCredentials]:
        self.minted.append(req.session_id)
        self.requests.append(req)
        return [ProviderCredentials("deepgram", f"fake-dg-{req.session_id}", req.deepgram_ttl_seconds),
                ProviderCredentials("anthropic", f"fake-an-{req.session_id}", req.lease_seconds)]


class UnconfiguredCredentialMinter:
    """Used until TRUEAI_CREDENTIAL_MODE is set. See backend/minters.py for the real ones."""
    shards = 1

    def mint(self, req: LeaseRequest) -> list[ProviderCredentials]:
        raise NotImplementedError("Provider keys aren't set up on this server yet.")

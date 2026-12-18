"""Per-request wiring: a database session, the signed-in account and the services."""

from collections.abc import Iterator
from dataclasses import dataclass

from fastapi import Depends, Request

from ..errors import ApiError
from ..models import Account
from ..services.auth import Auth
from ..services.free_mock import FreeMock
from ..services.leases import Leases
from ..services.passes import Passes
from ..services.refunds import Refunds
from ..services.usage import Usage


def get_db(request: Request) -> Iterator:
    with request.app.state.session_factory() as db:
        yield db


@dataclass
class Ctx:
    request: Request
    db: object

    @property
    def state(self):
        return self.request.app.state

    @property
    def auth(self) -> Auth:
        s = self.state
        return Auth(self.db, s.settings, s.clock, s.email)

    @property
    def passes(self) -> Passes:
        s = self.state
        return Passes(self.db, s.settings, s.clock, s.stripe)

    @property
    def usage(self) -> Usage:
        return Usage(self.db, self.state.clock)

    @property
    def leases(self) -> Leases:
        s = self.state
        return Leases(self.db, s.settings, s.clock, s.minter)

    @property
    def refunds(self) -> Refunds:
        return Refunds(self.db, self.state.clock, self.state.stripe, self.state.settings)

    @property
    def free_mock(self) -> FreeMock:
        return FreeMock(self.state.quota_store, self.state.clock)


def get_ctx(request: Request, db=Depends(get_db)) -> Ctx:
    return Ctx(request, db)


def bearer(request: Request) -> str:
    h = request.headers.get("authorization", "")
    if not h.lower().startswith("bearer ") or len(h) < 15:
        raise ApiError(401, "signed_out", "You're signed out. Sign in again to continue.")
    return h[7:].strip()


def current_account(request: Request, ctx: Ctx = Depends(get_ctx)) -> Account:
    return ctx.auth.account_for_token(bearer(request))

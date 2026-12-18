"""App factory. Everything outside the database comes in as an argument, so tests use fakes."""

import threading
import time
from collections import defaultdict, deque

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .api.checkout_pages import router as checkout_pages
from .api.routes import router, wellknown
from .config import Settings
from .credentials import CredentialMinter, UnconfiguredCredentialMinter
from .db import Base, Clock, make_engine, make_session_factory, utcnow
from .emailer import EmailSender, UnconfiguredEmailSender
from .errors import ApiError
from .jwt_signer import JwtSigner
from .middleware import RequestGuard
from .services.free_mock import DbQuotaStore
from .stripe_gateway import StripeGateway


class IpLimiter:
    """In-memory sliding window per client address. One server process only: use a shared store (Redis)
    if the backend ever runs as several instances."""

    def __init__(self, max_keys: int = 100_000):
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()
        self._max_keys = max_keys

    def _sweep(self, now: float, window_s: int) -> None:
        for k in [k for k, q in self._hits.items() if not q or q[-1] < now - window_s]:
            del self._hits[k]

    def retry_after(self, key: str, limit: int, window_s: int) -> float:
        """Seconds until allow() would let this key through again (0 if it would now)."""
        now = time.monotonic()
        with self._lock:
            q = self._hits.get(key)
            live = [t for t in (q or ()) if t >= now - window_s]
            if len(live) < limit:
                return 0.0
            return live[len(live) - limit] + window_s - now

    def allow(self, key: str, limit: int, window_s: int) -> bool:
        now = time.monotonic()
        with self._lock:
            if len(self._hits) >= self._max_keys:
                self._sweep(now, window_s)
            q = self._hits[key]
            while q and q[0] < now - window_s:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True


def _error(status: int, code: str, message: str, extra: dict | None = None,
           headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message, **(extra or {})}}, status_code=status,
                        headers=headers)


def create_app(settings: Settings, *, stripe: StripeGateway, email: EmailSender | None = None,
               minter: CredentialMinter | None = None, clock: Clock = utcnow, signer: JwtSigner | None = None,
               create_tables: bool = False) -> FastAPI:
    app = FastAPI(title="TrueAI backend", docs_url=None, redoc_url=None, openapi_url=None)  # no public API docs
    engine = make_engine(settings.database_url)
    if create_tables:  # tests; production uses `alembic upgrade head`
        Base.metadata.create_all(engine)
    app.state.settings, app.state.clock, app.state.stripe = settings, clock, stripe
    app.state.email = email or UnconfiguredEmailSender()
    app.state.minter = minter or UnconfiguredCredentialMinter()
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    app.state.quota_store = DbQuotaStore(app.state.session_factory, clock, settings.eligibility_key_bytes)
    app.state.ip_limiter = IpLimiter()
    app.state.signer = signer
    app.include_router(router)
    app.include_router(wellknown)
    app.include_router(checkout_pages)
    app.add_middleware(RequestGuard, max_body_bytes=settings.max_body_bytes)  # no CORS middleware: desktop client only

    @app.exception_handler(ApiError)
    async def _api_error(_: Request, e: ApiError):
        return _error(e.status, e.code, e.message, e.extra, e.headers)

    @app.exception_handler(RequestValidationError)
    async def _invalid(_: Request, e: RequestValidationError):
        # Name the fields only. Never echo values: they could be anything the sender typed.
        fields = sorted({".".join(str(x) for x in err["loc"][1:]) or "body" for err in e.errors()})
        return _error(422, "invalid_request", "Some fields are missing or not allowed: " + ", ".join(fields)
                      + ". TrueAI only accepts account, payment and hours information.")

    return app


def app_from_env() -> FastAPI:  # pragma: no cover - run with: uvicorn backend.app:app_from_env --factory
    from .config import ConfigError
    from .minters import build_minter
    from .stripe_gateway import StripeSdkGateway
    s = Settings.from_env()
    if not s.stripe_secret_key:
        raise ConfigError("Set STRIPE_SECRET_KEY (a test-mode key).")
    minter, signer = build_minter(s)
    return create_app(s, stripe=StripeSdkGateway(s.stripe_secret_key, s.stripe_webhook_secret), minter=minter,
                      signer=signer)

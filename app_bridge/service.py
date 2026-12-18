"""The dispatcher: one Bridge object holds the state of a running app and maps method names to handlers.

Handlers live in handlers_*.py and are registered with `register(bridge)`. Requests run on a small thread pool
so a long answer never blocks the next request; responses and events share one writer.
"""

import threading
import traceback
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from copilot_core.store import ProfileStore
from live.capture import CaptureError
from live.coding_help import CodingHelpError
from live.consent import ConsentLog, ConsentRequired
from live.imaging import ImageRejected
from mock_interview.plan import PlanError
from mock_interview.quota import QuotaError

from . import protocol
from .accounts import AccountService
from .appdata import AppData
from .backend_client import BackendClient, BackendRefused, BackendUnavailable
from .engine import Engine
from .protocol import BridgeError

Emit = Callable[[str, dict], None]

# Exceptions whose message was written for the user are passed through; anything else is reported by type only.
_USER_ERRORS: tuple[tuple[type, str], ...] = (
    (ConsentRequired, "consent_required"), (QuotaError, "quota"), (ImageRejected, "invalid_input"),
    (CodingHelpError, "coding_failed"), (CaptureError, "capture_failed"), (PlanError, "invalid_input"),
    (BackendUnavailable, "backend_unavailable"), (ValueError, "invalid_input"),
)


# The backend's refusal codes, as the codes the app branches on (docs/APP_BRIDGE.md).
_BACKEND_CODES = {"no_pass": "no_pass", "hours_used": "no_hours", "free_mock_unavailable": "quota",
                  "no_free_mock": "quota", "free_mock_over": "quota", "signed_out": "signed_out"}


def to_bridge_error(exc: Exception) -> BridgeError:
    if isinstance(exc, BridgeError):
        return exc
    if isinstance(exc, BackendRefused):
        # `backend_code` is the backend's own word for it (bad_code, terms_changed, ...) for screens that branch on it
        return BridgeError(_BACKEND_CODES.get(exc.code, "backend_refused"), exc.message,
                           {"backend_code": exc.code, **exc.data})
    for cls, code in _USER_ERRORS:
        if isinstance(exc, cls):
            return BridgeError(code, str(exc))
    return BridgeError("internal", f"Something went wrong inside TrueAI ({type(exc).__name__}). Nothing was lost; "
                       "try again, and restart the app if it keeps happening.")


class Bridge:
    def __init__(self, emit: Emit, backend: BackendClient | None, engine: Engine, data_dir: Path, workers: int = 8,
                 accounts: AccountService | None = None):
        """`backend` alone (tests, demo) is a signed-in fake; `accounts` is the real sign-in-aware service."""
        self.accounts = accounts or AccountService(demo=backend, emit=emit)
        self.accounts.emit = emit
        self.emit, self.engine = emit, engine
        self.data = AppData(Path(data_dir))
        self.store = ProfileStore(Path(data_dir))
        self.consent = ConsentLog(Path(data_dir) / "consent_log.jsonl")
        self.live = None            # handlers_live.LiveRun | None
        self.mock = None            # handlers_mock.MockRun | None
        self.lock = threading.RLock()
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="bridge")
        self.methods: dict[str, Callable[[dict], Any]] = {}
        from . import handlers_account, handlers_basic, handlers_live, handlers_mock, handlers_profile
        for mod in (handlers_basic, handlers_account, handlers_profile, handlers_live, handlers_mock):
            mod.register(self)

    @property
    def backend(self) -> BackendClient:
        """Whoever is signed in right now (or the signed-out stand-in). Read it per call, never keep it."""
        return self.accounts.current()

    # ---- request handling ----
    def call(self, method: str, params: dict) -> Any:
        fn = self.methods.get(method)
        if fn is None:
            raise BridgeError("unknown_method", f"The app asked the engine for something it doesn't know ({method}). "
                              "Update TrueAI and try again.")
        return fn(params)

    def handle_line(self, line: str | bytes, write: Callable[[str], None]) -> None:
        """Parse one request, run it on the pool, write its response. Never raises."""
        try:
            req = protocol.parse_request(line)
        except BridgeError as e:
            write(protocol.fail(None, e))
            return

        def run() -> None:
            try:
                result = self.call(req.method, req.params)
                if req.id is not None:
                    write(protocol.ok(req.id, result))
            except Exception as exc:  # every failure becomes a plain-language error response
                err = to_bridge_error(exc)
                if err.code == "internal":
                    traceback.print_exc()   # stderr only: type and location, never shown to the user
                if req.id is not None:
                    write(protocol.fail(req.id, err))
        self.pool.submit(run)

    def shutdown(self) -> None:
        """Stop anything still running when the app closes (a live session reports its hours first)."""
        for stopper in (getattr(self.live, "stop", None), getattr(self.mock, "stop", None)):
            if stopper:
                try:
                    stopper()
                except Exception:
                    traceback.print_exc()
        self.pool.shutdown(wait=False, cancel_futures=True)


def require(params: dict, key: str, typ: type = str) -> Any:
    """A required request parameter of the right type, or a plain-language error."""
    v = params.get(key)
    if not isinstance(v, typ) or (typ is str and not v.strip()):
        raise BridgeError("invalid_input", f"The app did not send '{key}'. Update TrueAI and try again.")
    return v

"""HttpBackendClient: the BackendClient protocol over the backend's HTTPS API (backend/api/routes.py).

Standard library only (urllib), behind a one-method transport so tests can run it against the FastAPI app in
process. It sends only what the endpoints take: session ids, a kind, seconds and an AI cost. Never audio,
transcripts, answers, resumes or screenshots.
"""

import json
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass

from mock_interview.quota import FREE_MINUTES

from .backend_client import (
    KINDS,
    UNREACHABLE,
    Account,
    BackendRefused,
    BackendUnavailable,
    FreeMockFinish,
    FreeMockStatus,
    FreeMockUnavailable,
    Hours,
    PassTerms,
    RefundQuote,
    SessionCredentials,
    UsageReport,
)

# send(method, path, json body or None, headers) -> (status, parsed JSON or None)
Transport = Callable[[str, str, dict | None, dict], tuple[int, dict | None]]
MAX_RESPONSE_BYTES = 1_000_000


def urllib_transport(base_url: str, timeout_s: float = 10.0) -> Transport:
    if not base_url.startswith("https://") and not base_url.startswith(("http://127.0.0.1", "http://localhost")):
        raise ValueError("The TrueAI backend address must use https.")
    base = base_url.rstrip("/")

    def send(method: str, path: str, body: dict | None, headers: dict) -> tuple[int, dict | None]:
        data = None if body is None else json.dumps(body).encode("utf-8")
        hdrs = {**headers, "Content-Type": "application/json", "Accept": "application/json"}
        req = urllib.request.Request(base + path, data=data, method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as r:
                return r.status, _parse(r.read(MAX_RESPONSE_BYTES + 1))
        except urllib.error.HTTPError as e:
            return e.code, _parse(e.read(MAX_RESPONSE_BYTES + 1))
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise BackendUnavailable(UNREACHABLE) from e
    return send


def _parse(raw: bytes) -> dict | None:
    if not raw or len(raw) > MAX_RESPONSE_BYTES:
        return None
    try:
        out = json.loads(raw)
    except ValueError:
        return None
    return out if isinstance(out, dict) else None


@dataclass
class HttpBackendClient:
    send: Transport
    token: str            # the bearer token from /v1/auth/verify-code (kept in the OS keychain, never on disk)
    account_id: str
    email: str

    def _call(self, method: str, path: str, body: dict | None = None, *, none_on: tuple[str, ...] = ()) -> dict | None:
        status, data = self.send(method, path, body, {"Authorization": f"Bearer {self.token}"})
        if 200 <= status < 300:
            if data is None:
                raise BackendUnavailable("TrueAI answered with something the app couldn't read. Try again soon.")
            return data
        err = (data or {}).get("error") or {}
        code, message = str(err.get("code") or "error"), str(err.get("message") or "")
        if code in none_on:
            return None
        if status >= 500 or status == 0:
            raise BackendUnavailable(message or UNREACHABLE)
        if status == 401:
            raise BackendRefused(401, "signed_out", "You're signed out of TrueAI. Sign in again to continue.")
        raise BackendRefused(status, code, message or "TrueAI turned that request down. Try again, or contact "
                             "support if it keeps happening.")

    def account(self) -> Account:
        return Account(self.account_id, self.email, "", True)   # signing in with an emailed code verifies the address

    def hours(self) -> Hours:
        return Hours.from_json(self._call("GET", "/v1/hours"))

    def current_pass(self) -> Hours:
        return Hours.from_json(self._call("GET", "/v1/passes/current"))

    def terms(self) -> PassTerms:
        return PassTerms.from_json(self._call("GET", "/v1/passes/terms"))

    def refund_quote(self) -> RefundQuote | None:
        d = self._call("GET", "/v1/refunds/quote", none_on=("no_pass",))
        return None if d is None else RefundQuote.from_json(d)

    def free_mock_status(self) -> FreeMockStatus:
        return FreeMockStatus.from_json(self._call("GET", "/v1/free-mock"))

    def claim_free_mock(self, session_id: str, minutes: int = FREE_MINUTES) -> None:
        try:
            self._call("POST", "/v1/free-mock/claim", {"session_id": session_id, "minutes": minutes})
        except BackendRefused as e:
            if e.code == "free_mock_unavailable":
                raise FreeMockUnavailable(e.message) from None
            raise

    def finish_free_mock(self, session_id: str, seconds_used: int) -> FreeMockFinish:
        body = {"session_id": session_id, "seconds_used": max(0, int(seconds_used))}
        return FreeMockFinish.from_json(self._call("POST", "/v1/free-mock/finish", body))

    def report_usage(self, session_id: str, kind: str, seconds: int, ai_cost_usd: float) -> UsageReport:
        if kind not in KINDS:
            raise ValueError(f"Unknown session kind {kind!r}.")
        return UsageReport.from_json(self._call("POST", "/v1/usage", {
            "session_id": session_id, "kind": kind, "seconds": max(0, int(seconds)),
            "ai_cost_usd": round(max(0.0, float(ai_cost_usd)), 6)}))

    def session_credentials(self, session_id: str, kind: str) -> SessionCredentials:
        if kind not in KINDS:
            raise ValueError(f"Unknown session kind {kind!r}.")
        return SessionCredentials.from_json(self._call("POST", "/v1/session/credentials",
                                                       {"session_id": session_id, "kind": kind}))

"""HttpBackendClient: the BackendClient protocol over the backend's HTTPS API (backend/api/routes.py).

Standard library only (urllib), behind a one-method transport so tests can run it against the FastAPI app in
process. It sends only what the endpoints take: session ids, a kind, seconds and an AI cost. Never audio,
transcripts, answers, resumes or screenshots.
"""

import json
import logging
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field

from mock_interview.quota import FREE_MINUTES

from .backend_client import (
    KINDS,
    UNREACHABLE,
    Account,
    BackendRefused,
    BackendUnavailable,
    Checkout,
    FreeMockFinish,
    FreeMockStatus,
    FreeMockUnavailable,
    Hours,
    PassTerms,
    Privacy,
    RefundQuote,
    RefundResult,
    SessionCredentials,
    UsageReport,
)

# send(method, path, json body or None, headers) -> (status, parsed JSON or None)
Transport = Callable[[str, str, dict | None, dict], tuple[int, dict | None]]
MAX_RESPONSE_BYTES = 1_000_000
log = logging.getLogger(__name__)


_TOKEN_RE = re.compile(r"[A-Za-z0-9._~+/=-]{1,4096}")   # what a bearer token may be (RFC 6750 b64token)
LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """The backend never redirects. Following one would send the Authorization header to wherever it points."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None     # urllib then raises the 3xx as an HTTPError


def release_build() -> bool:
    """A packaged engine (frozen) or one the release shell started: no plain http, no loopback backend.
    The shell sets TRUEAI_BUILD on the engine it starts (app/src-tauri/src/bridge.rs)."""
    return bool(getattr(sys, "frozen", False)) or os.environ.get("TRUEAI_BUILD", "").strip().lower() == "release"


def check_backend_url(base_url: str) -> str:
    """The backend address, checked: https with a real host name and nothing else in the authority (no user name,
    no password), no query or fragment. Development builds may also use this computer (127.0.0.1, localhost, ::1)
    over http. Raises ValueError otherwise."""
    bad = ValueError("The TrueAI backend address must use https.")
    if not base_url or any(c.isspace() or ord(c) < 32 or c == "\\" for c in base_url):
        raise bad
    try:
        u = urllib.parse.urlsplit(base_url)
        host, _port = (u.hostname or ""), u.port   # .port raises ValueError for a port that is not a number
    except ValueError:
        raise bad from None
    if u.username is not None or u.password is not None or "@" in u.netloc or u.query or u.fragment or not host:
        raise bad
    if u.scheme == "https" and host not in LOOPBACK and "." in host and not host.endswith("."):
        return base_url.rstrip("/")
    if host in LOOPBACK and u.scheme in ("http", "https") and not release_build():
        return base_url.rstrip("/")
    raise bad


def urllib_transport(base_url: str, timeout_s: float = 10.0) -> Transport:
    base = check_backend_url(base_url)
    local = (urllib.parse.urlsplit(base).hostname or "") in LOOPBACK
    # No redirects ever; and a development backend on this computer is reached directly, never through a proxy.
    handlers = [_NoRedirects()] + ([urllib.request.ProxyHandler({})] if local else [])
    opener = urllib.request.build_opener(*handlers)

    def send(method: str, path: str, body: dict | None, headers: dict) -> tuple[int, dict | None]:
        data = None if body is None else json.dumps(body).encode("utf-8")
        hdrs = {**headers, "Content-Type": "application/json", "Accept": "application/json"}
        req = urllib.request.Request(base + path, data=data, method=method, headers=hdrs)
        try:
            with opener.open(req, timeout=timeout_s) as r:
                return r.status, _parse(r.read(MAX_RESPONSE_BYTES + 1))
        except urllib.error.HTTPError as e:
            if 300 <= e.code < 400:
                raise BackendUnavailable(UNREACHABLE) from None
            return e.code, _with_retry_after(_parse(e.read(MAX_RESPONSE_BYTES + 1)), e.headers.get("Retry-After"))
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise BackendUnavailable(UNREACHABLE) from e
    return send


def _with_retry_after(data: dict | None, header: str | None) -> dict | None:
    """A 429's Retry-After header becomes error.retry_after_seconds, so the app can say how long to wait."""
    err = (data or {}).get("error")
    if isinstance(err, dict) and header and header.strip().isdigit():
        err.setdefault("retry_after_seconds", int(header))
    return data


def _parse(raw: bytes) -> dict | None:
    if not raw or len(raw) > MAX_RESPONSE_BYTES:
        return None
    try:
        out = json.loads(raw)
    except ValueError:
        return None
    return out if isinstance(out, dict) else None


def decode(status: int, data: dict | None, *, none_on: tuple[str, ...] = (), empty_ok: bool = False,
           signed_in: bool = True) -> dict | None:
    """Turn a response into its JSON, or into the right error. `signed_in=False` is for the sign-in endpoints, where
    a 401 means a wrong code, not an expired session."""
    if 200 <= status < 300:
        if data is None and not empty_ok:
            raise BackendUnavailable("TrueAI answered with something the app couldn't read. Try again soon.")
        return data or {}
    err = (data or {}).get("error") or {}
    code, message = str(err.get("code") or "error"), str(err.get("message") or "")
    if code in none_on:
        return None
    if status >= 500 or status == 0:
        raise BackendUnavailable(message or UNREACHABLE)
    if status == 401 and signed_in:
        raise BackendRefused(401, "signed_out", "You're signed out of TrueAI. Sign in again to continue.")
    extra = {k: v for k, v in err.items() if k not in ("code", "message")}
    raise BackendRefused(status, code, message or "TrueAI turned that request down. Try again, or contact "
                         "support if it keeps happening.", extra)


@dataclass
class HttpBackendClient:
    send: Transport
    token: str = field(repr=False)   # the bearer token from /v1/auth/verify-code (OS keychain, never on disk)
    account_id: str
    email: str
    on_signed_out: Callable[[], None] | None = None   # called when the backend says the token is no longer valid

    def _call(self, method: str, path: str, body: dict | None = None, *, none_on: tuple[str, ...] = (),
              empty_ok: bool = False) -> dict | None:
        status, data = self.send(method, path, body, {"Authorization": f"Bearer {self.token}"})
        try:
            return decode(status, data, none_on=none_on, empty_ok=empty_ok)
        except BackendRefused as e:
            if e.code == "signed_out" and self.on_signed_out:
                self.on_signed_out()
            raise

    def account(self) -> Account:
        return Account(self.account_id, self.email, "", True)   # signing in with an emailed code verifies the address

    def hours(self) -> Hours:
        return Hours.from_json(self._call("GET", "/v1/hours"))

    def current_pass(self) -> Hours:
        return Hours.from_json(self._call("GET", "/v1/passes/current"))

    def terms(self) -> PassTerms:
        return PassTerms.from_json(self._call("GET", "/v1/passes/terms"))

    def refund_quote(self) -> RefundQuote | None:
        d = self._call("GET", "/v1/refunds/quote", none_on=("no_pass", "refund_window_over"))
        return None if d is None else RefundQuote.from_json(d)

    def start_checkout(self, terms_version: str) -> Checkout:
        return Checkout.from_json(self._call("POST", "/v1/passes/checkout", {"accepted_terms_version": terms_version}))

    def request_refund(self) -> RefundResult:
        return RefundResult.from_json(self._call("POST", "/v1/refunds"))

    def sign_out(self) -> None:
        self._call("POST", "/v1/auth/sign-out", empty_ok=True)

    def delete_account(self) -> None:
        self._call("DELETE", "/v1/account", empty_ok=True)

    def privacy(self) -> Privacy:
        return public_privacy(self.send)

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
        try:
            return UsageReport.from_json(self._call("POST", "/v1/usage", {
                "session_id": session_id, "kind": kind, "seconds": max(0, int(seconds)),
                "ai_cost_usd": round(max(0.0, float(ai_cost_usd)), 6)}))
        except BackendRefused as e:
            if e.code != "pass_ended":
                raise
            # The pass is over and the refund amount is final: this time can't be added. Drop it without retrying.
            log.info("Not recording session %s: %s", session_id, e.message)
            return UsageReport(False, session_id, Hours(False, 0, 0, None))

    def session_credentials(self, session_id: str, kind: str) -> SessionCredentials:
        if kind not in KINDS:
            raise ValueError(f"Unknown session kind {kind!r}.")
        return SessionCredentials.from_json(self._call("POST", "/v1/session/credentials",
                                                       {"session_id": session_id, "kind": kind}))


# ---- before there is a token: the two sign-in calls and the public terms -----------------------------------------

def request_code(send: Transport, email: str) -> str:
    """POST /v1/auth/request-code. Returns the backend's message ("a 6-digit code is on its way...")."""
    data = decode(*send("POST", "/v1/auth/request-code", {"email": email}, {}), signed_in=False)
    return str((data or {}).get("message") or "A 6-digit code is on its way. It works for 10 minutes.")


def verify_code(send: Transport, email: str, code: str) -> tuple[str, str]:
    """POST /v1/auth/verify-code. Returns (bearer token, account id)."""
    data = decode(*send("POST", "/v1/auth/verify-code", {"email": email, "code": code}, {}), signed_in=False) or {}
    token = data.get("token")
    if not isinstance(token, str) or not _TOKEN_RE.fullmatch(token) or not data.get("account_id"):
        # A token that can't go in a header would make http.client print it in its error: refuse it here.
        raise BackendUnavailable("TrueAI answered with something the app couldn't read. Try again soon.")
    return token, str(data["account_id"])


def public_terms(send: Transport) -> PassTerms:
    return PassTerms.from_json(decode(*send("GET", "/v1/passes/terms", None, {})) or {})


def public_privacy(send: Transport) -> Privacy:
    d = decode(*send("GET", "/v1/privacy", None, {})) or {}
    return Privacy(str(d.get("version", "")), str(d.get("text", "")))

"""Who is signed in, and which backend client the engine uses because of it.

Two modes, chosen when the engine starts:
  live  `TRUEAI_BACKEND_URL` is set: the real backend over HTTPS. The token comes from the sign-in code and lives in
        the OS credential store (session_store.py); HttpBackendClient uses it.
  demo  no backend address: the in-memory FakeBackendClient, signed in as the sample person. Signing out and in
        again works (any email; the code is 123456), with a few fixed inputs that trigger each error state so every
        screen can be seen and tested: see DEMO_* below.

The app never receives the token. It only learns whether someone is signed in, and which email.
"""

import threading
from collections.abc import Callable

from . import backend_http
from .backend_client import (
    Account,
    BackendClient,
    BackendRefused,
    BackendUnavailable,
    Checkout,
    FakeBackendClient,
    FreeMockFinish,
    FreeMockStatus,
    Hours,
    PassTerms,
    Privacy,
    RefundQuote,
    RefundResult,
    SessionCredentials,
    UsageReport,
)
from .backend_http import HttpBackendClient, Transport
from .session_store import MemoryStore, Saved, StoreUnavailable, TokenStore

SIGNED_OUT = BackendRefused(401, "signed_out", "You're signed out of TrueAI. Sign in again to continue.")
DEMO_CODE = "123456"
DEMO_EXPIRED_CODE = "111111"         # "that code ran out"
DEMO_OFFLINE_EMAIL = "offline@example.com"   # "we couldn't reach TrueAI"
DEMO_LIMIT_EMAIL = "limit@example.com"       # "too many codes", with a wait time
DEMO_TRIES = 5


class SignedOutBackend:
    """What the engine talks to when nobody is signed in: no hours, no pass, and a clear message for anything else."""

    def __init__(self, terms: Callable[[], PassTerms], privacy: Callable[[], Privacy]):
        self._terms, self._privacy = terms, privacy

    def _no(self):
        raise SIGNED_OUT

    def account(self) -> Account: self._no()
    def hours(self) -> Hours: return Hours(False, 0, 0, None)
    def current_pass(self) -> Hours: return Hours(False, 0, 0, None)
    def terms(self) -> PassTerms: return self._terms()
    def privacy(self) -> Privacy: return self._privacy()
    def refund_quote(self) -> RefundQuote | None: return None
    def start_checkout(self, terms_version: str) -> Checkout: self._no()
    def request_refund(self) -> RefundResult: self._no()
    def sign_out(self) -> None: return None
    def delete_account(self) -> None: self._no()
    def free_mock_status(self) -> FreeMockStatus: self._no()
    def claim_free_mock(self, session_id: str, minutes: int = 15) -> None: self._no()
    def finish_free_mock(self, session_id: str, seconds_used: int) -> FreeMockFinish: self._no()
    def report_usage(self, session_id: str, kind: str, seconds: int, ai_cost_usd: float) -> UsageReport: self._no()
    def session_credentials(self, session_id: str, kind: str) -> SessionCredentials: self._no()


class AccountService:
    def __init__(self, *, demo: FakeBackendClient | None = None, send: Transport | None = None,
                 store: TokenStore | None = None, emit: Callable[[str, dict], None] | None = None):
        if (demo is None) == (send is None):
            raise ValueError("Give either a demo backend or a transport for the real one.")
        self.demo, self.send = demo, send
        self.store: TokenStore = store or MemoryStore()
        self.emit = emit or (lambda *_: None)
        self._lock = threading.RLock()
        self._client: BackendClient | None = demo
        self._email = demo.email if demo else ""
        self.remembered = False
        self._signed_out = SignedOutBackend(self._public_terms, self._public_privacy)
        self._demo_tries = DEMO_TRIES

    @classmethod
    def live(cls, send: Transport, store: TokenStore) -> "AccountService":
        svc = cls(send=send, store=store)
        svc._restore()
        return svc

    # ---- state ----
    @property
    def mode(self) -> str:
        return "demo" if self.demo is not None else "live"

    def current(self) -> BackendClient:
        return self._client or self._signed_out

    def status(self) -> dict:
        return {"mode": self.mode, "signed_in": self._client is not None, "email": self._email if self._client else "",
                "remembered": self.remembered}

    def _changed(self) -> None:
        self.emit("auth.changed", self.status())

    def _restore(self) -> None:
        saved = self.store.load()
        if saved:
            self._client = self._http(saved)
            self._email, self.remembered = saved.email, True

    def _http(self, s: Saved) -> HttpBackendClient:
        client = HttpBackendClient(self.send, s.token, s.account_id, s.email)
        client.on_signed_out = lambda: self._lost(client)
        return client

    def _lost(self, client: BackendClient | None = None) -> None:
        """The backend no longer accepts the token (it expired or was revoked elsewhere). A late 401 for a session
        that has already been replaced (signed out, then in again) changes nothing."""
        with self._lock:
            if self.demo is not None or self._client is None:
                return
            if client is not None and client is not self._client:
                return
            self._client, self.remembered = None, False
            self.store.clear()
        self._changed()

    def _public_privacy(self) -> Privacy:
        return self.demo.privacy() if self.demo is not None else backend_http.public_privacy(self.send)

    def _public_terms(self) -> PassTerms:
        return self.demo.terms() if self.demo is not None else backend_http.public_terms(self.send)

    # ---- sign in ----
    def request_code(self, email: str) -> dict:
        email = email.strip()
        if self.demo is not None:
            if email.lower() == DEMO_OFFLINE_EMAIL:
                raise BackendUnavailable("We could not reach TrueAI. Check your connection and try again.")
            if email.lower() == DEMO_LIMIT_EMAIL:
                raise BackendRefused(429, "too_many_codes", "Too many codes requested. Wait a few minutes, then try "
                                     "again.", {"retry_after_seconds": 300})
            if "@" not in email or "." not in email.rsplit("@", 1)[-1]:
                raise BackendRefused(422, "bad_email", "That doesn't look like an email address. Check it and try "
                                     "again.")
            self._demo_tries = DEMO_TRIES
            return {"message": "If that address is right, a 6-digit code is on its way. It works for 10 minutes. "
                    f"(Demo: the code is {DEMO_CODE}.)", "email": email.lower()}
        msg = backend_http.request_code(self.send, email)
        return {"message": msg, "email": email.lower()}

    def verify_code(self, email: str, code: str) -> dict:
        email, code = email.strip().lower(), "".join(code.split())
        if self.demo is not None:
            self._verify_demo(code)
            with self._lock:
                self._client, self._email = self.demo, email
        else:
            token, account_id = backend_http.verify_code(self.send, email, code)
            saved = Saved(token, account_id, email)
            with self._lock:
                self._client, self._email = self._http(saved), email
                try:
                    self.store.save(saved)
                    self.remembered = True
                except StoreUnavailable:
                    self.remembered = False   # signed in for this run only; says so on screen
        self._changed()
        return self.status()

    def _verify_demo(self, code: str) -> None:
        if code == DEMO_EXPIRED_CODE:
            raise BackendRefused(401, "bad_code", "That code has expired. Ask for a new one.", {"expired": True})
        if code != DEMO_CODE:
            self._demo_tries -= 1
            if self._demo_tries <= 0:
                raise BackendRefused(429, "too_many_tries", "Too many wrong tries. Ask for a new code.")
            raise BackendRefused(401, "bad_code", "That code didn't work. Check it, or ask for a new one.",
                                 {"tries_left": self._demo_tries})

    # ---- sign out, delete ----
    def sign_out(self) -> dict:
        """Ends the session here for certain, and on the server when it can be reached."""
        with self._lock:
            client, self._client = self._client, None
            self.store.clear()
            self.remembered = False
        notified = True
        if client is not None:
            try:
                client.sign_out()
            except BackendUnavailable:
                notified = False
            except BackendRefused:
                pass   # the server had already ended it
        self._changed()
        return {"server_notified": notified}

    def delete_account(self) -> None:
        client = self._client
        if client is None:
            raise SIGNED_OUT
        client.delete_account()    # refused while a pass is open: the backend's message goes to the screen
        with self._lock:
            self._client, self.remembered = None, False
            self.store.clear()
        self._changed()

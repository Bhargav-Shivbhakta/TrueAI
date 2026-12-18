"""Where the sign-in token may go: only the OS credential store's real backends, and only the backend address the
engine was started with, over https (plain http to this computer only in development builds)."""

import http.server
import threading

import pytest

from app_bridge import backend_http
from app_bridge.accounts import AccountService
from app_bridge.backend_client import BackendRefused, BackendUnavailable
from app_bridge.backend_http import HttpBackendClient, urllib_transport
from app_bridge.session_store import KeyringStore, MemoryStore, Saved, StoreUnavailable

# ---- the backend address --------------------------------------------------------------------------------------------

EVIL = "evil" + ".example"


@pytest.mark.parametrize("url", [
    "http://localhost." + EVIL,
    "http://127.0.0.1." + EVIL,
    "http://localhost@" + EVIL,
    "http://127.0.0.1:8000@" + EVIL,
    "http://localhost:8000\\@" + EVIL,
    "https://user:pw@api.trueai.app",
    "https://api.trueai.app@" + EVIL,
    "https://",
    "https:///v1",
    "https://api.trueai.app?next=x",
    "https://api.trueai.app#x",
    "https://api.trueai.app\n.x",
    "https://api.trueai.app /x",
    "ftp://api.trueai.app",
    "http://api.trueai.app",
    "http://0.0.0.0:8000",
    "http://192.168.1.5:8000",
    "api.trueai.app",
])
def test_an_address_that_only_looks_like_https_or_loopback_is_refused(url, monkeypatch):
    monkeypatch.delenv("TRUEAI_BUILD", raising=False)
    with pytest.raises(ValueError):
        urllib_transport(url)


@pytest.mark.parametrize("url", ["https://api.trueai.app", "https://api.trueai.app/", "HTTPS://api.trueai.app/v",
                                 "http://127.0.0.1:8000", "http://localhost:8000/", "http://[::1]:8000"])
def test_https_and_development_loopback_are_accepted(url, monkeypatch):
    monkeypatch.delenv("TRUEAI_BUILD", raising=False)
    urllib_transport(url)


@pytest.mark.parametrize("url", ["http://127.0.0.1:8000", "http://localhost:8000", "https://127.0.0.1:8000",
                                 "https://localhost"])
def test_a_release_build_never_talks_to_this_computer(url, monkeypatch):
    monkeypatch.setenv("TRUEAI_BUILD", "release")
    with pytest.raises(ValueError):
        urllib_transport(url)
    urllib_transport("https://api.trueai.app")


def test_a_frozen_engine_is_a_release_build_whatever_the_environment_says(monkeypatch):
    monkeypatch.setenv("TRUEAI_BUILD", "debug")
    monkeypatch.setattr(backend_http.sys, "frozen", True, raising=False)
    with pytest.raises(ValueError):
        urllib_transport("http://127.0.0.1:8000")


class _Server:
    """A local HTTP server that redirects, and records every request it sees with its Authorization header."""

    def __init__(self, handler_body):
        seen = self.seen = []

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                seen.append((self.path, self.headers.get("Authorization")))
                handler_body(self)

        self.httpd = http.server.HTTPServer(("127.0.0.1", 0), H)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def test_a_redirect_is_never_followed_so_the_token_cant_be_sent_elsewhere(monkeypatch):
    monkeypatch.delenv("TRUEAI_BUILD", raising=False)
    target = _Server(lambda h: (h.send_response(200), h.end_headers(), h.wfile.write(b"{}")))

    def redirect(h):
        h.send_response(302)
        h.send_header("Location", f"http://localhost:{target.port}/stolen")
        h.end_headers()

    origin = _Server(redirect)
    try:
        client = HttpBackendClient(urllib_transport(f"http://127.0.0.1:{origin.port}"), "secret-token", "a", "e")
        with pytest.raises(BackendUnavailable):
            client.hours()
        assert origin.seen == [("/v1/hours", "Bearer secret-token")]
        assert target.seen == []                       # the redirect target never saw the request, or the token
    finally:
        origin.close()
        target.close()


def test_a_loopback_backend_is_reached_directly_never_through_a_proxy(monkeypatch):
    monkeypatch.delenv("TRUEAI_BUILD", raising=False)
    proxy = _Server(lambda h: (h.send_response(200), h.end_headers(), h.wfile.write(b"{}")))
    backend = _Server(lambda h: (h.send_response(200), h.send_header("Content-Type", "application/json"),
                                 h.end_headers(), h.wfile.write(b'{"has_pass": false}')))
    monkeypatch.setenv("http_proxy", f"http://127.0.0.1:{proxy.port}")
    monkeypatch.setenv("HTTP_PROXY", f"http://127.0.0.1:{proxy.port}")
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    try:
        send = urllib_transport(f"http://localhost:{backend.port}")
        assert send("GET", "/v1/hours", None, {"Authorization": "Bearer t"})[0] == 200
        assert proxy.seen == [] and len(backend.seen) == 1
    finally:
        proxy.close()
        backend.close()


# ---- the token in memory: never in a repr, so never in a log line or a traceback -------------------------------

def test_the_token_is_not_in_any_repr():
    saved = Saved("secret-token", "acct", "a@example.com")
    client = HttpBackendClient(lambda *a: (200, {}), "secret-token", "acct", "a@example.com")
    assert "secret-token" not in repr(saved) and "secret-token" not in str(saved)
    assert "secret-token" not in repr(client)


# ---- a 401 for an old session doesn't sign out the new one ----------------------------------------------------------

def test_a_late_401_from_a_previous_session_does_not_sign_out_the_current_one():
    store = MemoryStore()
    replies = {"verify": [("tok-1", "acct"), ("tok-2", "acct")]}

    def send(method, path, body, headers):
        if path == "/v1/auth/verify-code":
            tok, acct = replies["verify"].pop(0)
            return 200, {"token": tok, "account_id": acct}
        if headers.get("Authorization") == "Bearer tok-1":
            return 401, {"error": {"code": "unauthorized", "message": "no"}}
        return 200, {"has_pass": False, "seconds_left": 0, "seconds_total": 0, "pass_ends": None}

    svc = AccountService.live(send, store)
    svc.verify_code("a@example.com", "123456")
    old = svc.current()
    svc.sign_out()
    svc.verify_code("a@example.com", "123456")
    with pytest.raises(BackendRefused):
        old.hours()                                   # the old token's request comes back 401 late
    assert svc.status()["signed_in"] is True
    assert store.load().token == "tok-2"


# ---- the credential store: only real, encrypted OS stores ----------------------------------------------------------

class Backend:
    """A credential-store backend that keeps entries in a dict."""

    def __init__(self, module, name="Keyring", fail_set=False):
        self.__class__ = type(name, (Backend,), {"__module__": module})
        self.items, self.fail_set = {}, fail_set

    def get_password(self, s, u):
        return self.items.get((s, u))

    def set_password(self, s, u, v):
        if self.fail_set:
            raise NotImplementedError
        self.items[(s, u)] = v

    def delete_password(self, s, u):
        self.items.pop((s, u))


class Module:
    def __init__(self, backend):
        self.backend = backend

    def get_keyring(self):
        return self.backend

    # The module-level helpers behave like keyring's: through the chainer, falling through to the next backend.
    def _all(self):
        return getattr(self.backend, "backends", None) or [self.backend]

    def get_password(self, s, u):
        return next((v for b in self._all() if (v := b.get_password(s, u)) is not None), None)

    def set_password(self, s, u, v):
        for b in self._all():
            try:
                return b.set_password(s, u, v)
            except NotImplementedError:
                pass

    def delete_password(self, s, u):
        for b in self._all():
            try:
                return b.delete_password(s, u)
            except (NotImplementedError, KeyError):
                pass


def chainer(*backends):
    c = Backend("keyring.backends.chainer", "ChainerBackend")
    c.backends = list(backends)
    return c


@pytest.mark.parametrize("module,name", [
    ("keyrings.alt.file", "PlaintextKeyring"), ("keyrings.alt.file", "EncryptedKeyring"),
    ("keyrings.alt.Windows", "RegistryKeyring"), ("keyrings.alt.Windows", "EncryptedKeyring"),
    ("keyrings.alt.Gnome", "Keyring"), ("keyrings.alt.Google", "DocsKeyring"),
    ("keyrings.alt.multi", "MultipartKeyringWrapper"), ("keyrings.cryptfile.cryptfile", "CryptFileKeyring"),
    ("keyring_pass", "PasswordStoreBackend"), ("keyring.backends.fail", "Keyring"),
    ("keyring.backends.null", "Keyring"),
    ("keyring.backends.chainer", "ChainerBackend"), ("my_plugin", "WinVaultKeyring"),
])
def test_anything_but_a_known_os_store_is_refused(module, name):
    b = Backend(module, name)
    s = KeyringStore(Module(b))
    with pytest.raises(StoreUnavailable):
        s.save(Saved("t", "a", "e"))
    assert b.items == {} and s.load() is None


@pytest.mark.parametrize("module,name", [
    ("keyring.backends.Windows", "WinVaultKeyring"), ("keyring.backends.macOS", "Keyring"),
    ("keyring.backends.SecretService", "Keyring"), ("keyring.backends.libsecret", "Keyring"),
    ("keyring.backends.kwallet", "DBusKeyring"), ("keyring.backends.kwallet", "DBusKeyringKWallet4"),
])
def test_the_os_stores_are_accepted(module, name):
    b = Backend(module, name)
    s = KeyringStore(Module(b))
    s.save(Saved("t", "a", "e"))
    assert s.load().token == "t"
    s.clear()
    assert b.items == {}


def test_a_chainer_uses_only_its_secure_backend_and_never_falls_through_to_a_file():
    secret = Backend("keyring.backends.SecretService", fail_set=True)   # locked, say
    plain = Backend("keyrings.alt.file", "PlaintextKeyring")
    s = KeyringStore(Module(chainer(secret, plain)))
    with pytest.raises(StoreUnavailable):
        s.save(Saved("t", "a", "e"))
    assert plain.items == {}


def test_a_chainer_with_a_plaintext_backend_first_still_writes_only_to_the_secure_one():
    plain = Backend("keyrings.alt.file", "PlaintextKeyring")
    plain.items[("TrueAI", "session")] = '{"token": "planted", "account_id": "x", "email": "x"}'
    vault = Backend("keyring.backends.Windows", "WinVaultKeyring")
    s = KeyringStore(Module(chainer(plain, vault)))
    assert s.load() is None                           # a token in a plain file is never read
    s.save(Saved("t", "a", "e"))
    assert '"t"' in vault.items[("TrueAI", "session")]
    assert plain.items[("TrueAI", "session")].count("planted") == 1


def test_a_chainer_with_nothing_secure_is_refused():
    with pytest.raises(StoreUnavailable):
        KeyringStore(Module(chainer(Backend("keyring.backends.fail"), Backend("keyrings.alt.file", "PlaintextKeyring")))
                     ).save(Saved("t", "a", "e"))


def test_the_real_keyring_package_picks_a_named_os_backend_from_its_chainer(monkeypatch):
    keyring = pytest.importorskip("keyring")
    from keyring.backends import chainer as kchainer
    from keyring.backends import fail

    vault = Backend("keyring.backends.Windows", "WinVaultKeyring")
    monkeypatch.setattr(kchainer.ChainerBackend, "backends", [fail.Keyring(), vault], raising=False)
    previous = keyring.get_keyring()
    keyring.set_keyring(kchainer.ChainerBackend())
    try:
        s = KeyringStore()
        s.save(Saved("tok", "acct", "a@example.com"))
        assert s.load().token == "tok" and vault.items
    finally:
        keyring.set_keyring(previous)


@pytest.mark.parametrize("token", ["abc\ndef", "abc def", "abc\r\nX-Evil: 1", "", "t" * 5000, "tök"])
def test_a_token_that_couldnt_be_sent_as_a_header_is_refused_at_sign_in(token):
    """Otherwise http.client would raise "Invalid header value b'Bearer <token>'" and the traceback on stderr would
    carry it."""
    def send(method, path, body, headers):
        return 200, {"token": token, "account_id": "acct"}
    store = MemoryStore()
    svc = AccountService.live(send, store)
    with pytest.raises(BackendUnavailable):
        svc.verify_code("a@example.com", "123456")
    assert store.load() is None and not svc.status()["signed_in"]

"""Where the sign-in token is kept between launches: the operating system's credential store (Windows Credential
Locker, macOS Keychain, Secret Service on Linux) through the `keyring` package (MIT). Never a file, never the web
view's localStorage, and the token is never sent to the app's screens: it stays in this process.

If the system has no usable credential store (a bare Linux session, say), nothing is saved and the person signs in
again next time. There is no plain-text fallback.
"""

import json
from dataclasses import asdict, dataclass, field
from typing import Protocol

SERVICE = "TrueAI"
ACCOUNT = "session"
# The only stores the token may go in: each operating system's own encrypted credential store, as the keyring package
# names them. Anything else is refused, whatever it calls itself: keyrings.alt's file, registry and "encrypted file"
# stores, the fail and null stores, the chainer itself, and any third-party plugin.
SECURE_BACKENDS = frozenset({
    "keyring.backends.Windows.WinVaultKeyring",      # Windows Credential Locker
    "keyring.backends.macOS.Keyring",                # macOS Keychain
    "keyring.backends.SecretService.Keyring",        # GNOME Keyring / KeePassXC over Secret Service
    "keyring.backends.libsecret.Keyring",
    "keyring.backends.kwallet.DBusKeyring",          # KDE Wallet
    "keyring.backends.kwallet.DBusKeyringKWallet4",
})
NO_STORE = "This computer has no secure place to keep your sign-in."


def _name(backend) -> str:
    return f"{type(backend).__module__}.{type(backend).__qualname__}"


@dataclass(frozen=True)
class Saved:
    token: str = field(repr=False)     # never in a log line, an error message or a traceback
    account_id: str
    email: str


class StoreUnavailable(RuntimeError):
    """The system has no secure place to keep the sign-in."""


class TokenStore(Protocol):
    def load(self) -> Saved | None: ...
    def save(self, s: Saved) -> None:
        """Raises StoreUnavailable when it can't be kept securely."""
        ...
    def clear(self) -> None: ...


class MemoryStore:
    """Nothing survives a restart. Used in demo mode and when the system has no credential store."""

    def __init__(self):
        self._saved: Saved | None = None

    def load(self) -> Saved | None:
        return self._saved

    def save(self, s: Saved) -> None:
        self._saved = s

    def clear(self) -> None:
        self._saved = None


class KeyringStore:
    """The token in the OS credential store. It talks to one named secure backend directly, never through keyring's
    chainer: the chainer reads from and writes to whichever backend answers first, which can be a plain file."""

    def __init__(self, keyring_module=None):
        self._kr = keyring_module

    def _keyring(self):
        if self._kr is None:
            try:
                import keyring
            except ImportError as e:
                raise StoreUnavailable(NO_STORE) from e
            self._kr = keyring
        return self._kr

    def _backend(self):
        """The secure backend to use, or StoreUnavailable. From a chainer, its highest-priority secure backend."""
        try:
            chosen = self._keyring().get_keyring()
            candidates = list(getattr(chosen, "backends", None) or []) if _name(chosen).endswith(".ChainerBackend") \
                else [chosen]
        except StoreUnavailable:
            raise
        except Exception as e:
            raise StoreUnavailable(NO_STORE) from e
        for b in candidates:      # the chainer lists them highest priority first
            if _name(b) in SECURE_BACKENDS:
                return b
        raise StoreUnavailable(NO_STORE)

    def load(self) -> Saved | None:
        try:
            raw = self._backend().get_password(SERVICE, ACCOUNT)
        except Exception:
            return None
        if not raw:
            return None
        try:
            d = json.loads(raw)
            return Saved(str(d["token"]), str(d["account_id"]), str(d["email"]))
        except (ValueError, KeyError, TypeError):
            return None

    def save(self, s: Saved) -> None:
        backend = self._backend()
        try:
            backend.set_password(SERVICE, ACCOUNT, json.dumps(asdict(s)))
        except Exception as e:
            raise StoreUnavailable("This computer wouldn't keep your sign-in.") from e

    def clear(self) -> None:
        try:
            self._backend().delete_password(SERVICE, ACCOUNT)
        except Exception:
            pass   # nothing was stored, or the store is gone: either way there is nothing left to remove

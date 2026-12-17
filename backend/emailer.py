"""Sending the sign-in code. The real provider is configuration (TRUEAI_EMAIL_PROVIDER), not code yet."""

from typing import Protocol


class EmailNotConfigured(RuntimeError):
    pass


class EmailSender(Protocol):
    def send_login_code(self, to: str, code: str) -> None: ...


class FakeEmailSender:
    def __init__(self):
        self.outbox: list[tuple[str, str]] = []

    def send_login_code(self, to: str, code: str) -> None:
        self.outbox.append((to, code))

    def last_code(self, to: str) -> str:
        return [c for t, c in self.outbox if t == to.lower()][-1]


class UnconfiguredEmailSender:
    """Used until a provider is chosen. TODO(human): pick one (Postmark, SES, Resend...) and implement
    send_login_code behind this same interface; read its key from an environment variable."""

    def send_login_code(self, to: str, code: str) -> None:
        raise EmailNotConfigured("Sign-in email isn't set up on this server yet.")

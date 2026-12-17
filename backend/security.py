"""Hashing and token helpers. Codes and tokens are stored hashed; comparisons are constant-time."""

import hashlib
import hmac
import secrets


def new_code() -> str:
    return f"{secrets.randbelow(10**6):06d}"


def new_token() -> str:
    return secrets.token_urlsafe(32)


def new_id() -> str:
    return secrets.token_hex(16)


def hash_code(secret: str, email: str, code: str) -> str:
    """HMAC with the server secret: a six-digit code has too little entropy to protect with a plain hash."""
    return hmac.new(secret.encode(), f"{email}\x00{code}".encode(), hashlib.sha256).hexdigest()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()  # tokens are 256 random bits: no pepper needed


def same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def email_tag(email: str) -> str:
    """Short stable tag for logs, so we never log an address."""
    return hashlib.sha256(email.encode()).hexdigest()[:8]

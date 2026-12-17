"""Signing the JWTs that Anthropic's Workload Identity Federation exchanges for a short-lived token.

TODO(human): in production the key lives in a KMS (EC P-256) and a `KmsSigner` implements JwtSigner by calling
its sign API; LocalKeySigner below is for tests and local development only.
"""

import base64
import hashlib
import json
from typing import Protocol

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


class JwtSigner(Protocol):
    def sign(self, claims: dict) -> str: ...
    def jwks(self) -> dict: ...


def _b64(n: int, size: int) -> str:
    return base64.urlsafe_b64encode(n.to_bytes(size, "big")).rstrip(b"=").decode()


class LocalKeySigner:
    """ES256 with a key held in memory. `kid` is the RFC 7638 thumbprint of the public key."""

    def __init__(self, private_key: ec.EllipticCurvePrivateKey):
        if not isinstance(private_key.curve, ec.SECP256R1):
            raise ValueError("The signing key must be an EC P-256 key.")
        self._key = private_key
        nums = private_key.public_key().public_numbers()
        self._jwk = {"kty": "EC", "crv": "P-256", "x": _b64(nums.x, 32), "y": _b64(nums.y, 32)}
        thumb = json.dumps(self._jwk, sort_keys=True, separators=(",", ":")).encode()
        self.kid = base64.urlsafe_b64encode(hashlib.sha256(thumb).digest()).rstrip(b"=").decode()

    @classmethod
    def from_pem(cls, pem: str) -> "LocalKeySigner":
        return cls(serialization.load_pem_private_key(pem.encode(), password=None))

    @classmethod
    def generate(cls) -> "LocalKeySigner":
        return cls(ec.generate_private_key(ec.SECP256R1()))

    def sign(self, claims: dict) -> str:
        return jwt.encode(claims, self._key, algorithm="ES256", headers={"kid": self.kid})

    def jwks(self) -> dict:
        return {"keys": [{**self._jwk, "kid": self.kid, "use": "sig", "alg": "ES256"}]}

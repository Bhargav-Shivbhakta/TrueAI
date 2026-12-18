"""Request bodies. Every model forbids unknown fields, so a body that carries audio, a transcript, a resume,
a prompt or an answer is rejected, not quietly stored or ignored."""

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SESSION_ID = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
Kind = Literal["live", "mock", "free_mock"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RequestCodeBody(Strict):
    email: str = Field(max_length=254)


class VerifyCodeBody(Strict):
    email: str = Field(max_length=254)
    code: str = Field(pattern=r"^\d{6}$")


class CheckoutBody(Strict):
    accepted_terms_version: str = Field(max_length=32)


class UsageBody(Strict):
    session_id: str = SESSION_ID
    kind: Kind
    seconds: int = Field(ge=0, le=12 * 3600)
    ai_cost_usd: float = Field(ge=0, le=1000)

    @field_validator("ai_cost_usd")
    @classmethod
    def _finite(cls, v: float) -> float:
        if not math.isfinite(v):
            raise ValueError("must be a number")
        return v


class CredentialsBody(Strict):
    session_id: str = SESSION_ID
    kind: Kind


class FreeMockClaimBody(Strict):
    session_id: str = SESSION_ID
    minutes: int = Field(default=15, ge=1, le=60)


class FreeMockFinishBody(Strict):
    session_id: str = SESSION_ID
    seconds_used: int = Field(ge=0, le=12 * 3600)


class RefundBody(Strict):
    pass_id: str | None = Field(default=None, min_length=1, max_length=32, pattern=r"^[A-Za-z0-9]+$")

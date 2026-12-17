"""Free-session policy and the cost meter that enforces the AI-cost cap.

The backend (Phase 4) stores only account id, a used flag and minutes: never audio, transcripts or answers.
"""

import threading
import uuid
from dataclasses import dataclass, field
from typing import Protocol

from .pricing import STT_USD_PER_MINUTE, TTS_USD_PER_1K_CHARS, llm_cost_usd

FREE_MINUTES = 15
DEFAULT_COST_CAP_USD = 1.00
DEBRIEF_RESERVE_USD = 0.15  # held back so the Opus debrief and the closing line always fit under the cap


class QuotaError(RuntimeError):
    """Raised with a plain-language message that can be shown to the user as is."""


class NotVerified(QuotaError):
    pass


class FreeSessionUsed(QuotaError):
    pass


class FreeSessionTooLong(QuotaError):
    pass


class QuotaStore(Protocol):
    def is_verified(self, account_id: str) -> bool: ...
    def free_session_used(self, account_id: str) -> bool: ...
    def try_claim_free_session(self, account_id: str, session_id: str, minutes: int) -> bool:
        """Atomically mark the free session used. False if it already was. The backend must do this in one
        step (for example a conditional insert), never as a read followed by a write: two sessions started
        at once from the same account must not both get the free session."""
        ...
    def release_free_session(self, account_id: str, session_id: str) -> None: ...


@dataclass
class InMemoryQuotaStore:
    """Test and CLI stand-in for the Phase 4 backend."""
    verified: set[str] = field(default_factory=set)
    used: dict[str, tuple[str, int]] = field(default_factory=dict)  # account -> (session id, minutes)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def is_verified(self, account_id: str) -> bool:
        return account_id in self.verified

    def free_session_used(self, account_id: str) -> bool:
        return account_id in self.used

    def try_claim_free_session(self, account_id: str, session_id: str, minutes: int) -> bool:
        with self._lock:
            if account_id in self.used:
                return False
            self.used[account_id] = (session_id, minutes)
            return True

    def release_free_session(self, account_id: str, session_id: str) -> None:
        with self._lock:
            if self.used.get(account_id, ("",))[0] == session_id:
                del self.used[account_id]


def claim_free_session(store: QuotaStore, account_id: str, session_id: str, minutes: int = FREE_MINUTES) -> None:
    """One free 15-minute mock per verified account. Claims it, or raises a QuotaError."""
    if not store.is_verified(account_id):
        raise NotVerified("Verify your account to get your free mock interview.")
    if minutes > FREE_MINUTES:
        raise FreeSessionTooLong(f"The free mock interview is {FREE_MINUTES} minutes. Pick {FREE_MINUTES} or fewer.")
    if not store.try_claim_free_session(account_id, session_id, minutes):
        raise FreeSessionUsed("You've already used your free mock interview.")


class CostMeter:
    """Tracks STT seconds, TTS characters and LLM tokens, and says when the cap would be passed."""

    def __init__(self, cap_usd: float = DEFAULT_COST_CAP_USD, reserve_usd: float = DEBRIEF_RESERVE_USD):
        self.cap_usd = cap_usd
        self.reserve_usd = reserve_usd
        self.stt_seconds = 0.0
        self.tts_chars = 0
        self.llm_usd = 0.0
        self.llm_tokens = {"input_tokens": 0, "output_tokens": 0,
                           "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
        self._seen: dict[int, tuple] = {}  # id(llm) -> (llm, usage already counted)

    @property
    def stt_usd(self) -> float:
        return self.stt_seconds / 60 * STT_USD_PER_MINUTE

    @property
    def tts_usd(self) -> float:
        return self.tts_chars / 1000 * TTS_USD_PER_1K_CHARS

    @property
    def total_usd(self) -> float:
        return self.stt_usd + self.tts_usd + self.llm_usd

    def add_stt(self, seconds: float) -> None:
        self.stt_seconds += max(0.0, seconds)

    def add_tts(self, text: str) -> None:
        self.tts_chars += len(text)

    def sync_llm(self, llm) -> None:
        """Count whatever a copilot_core LLM (or a fake with the same .usage and .model) has used since last time."""
        usage = dict(llm.usage)
        _, before = self._seen.get(id(llm), (None, {}))
        delta = {k: usage.get(k, 0) - before.get(k, 0) for k in self.llm_tokens}
        self._seen[id(llm)] = (llm, usage)  # keep the object alive so its id is never reused by another one
        for k, v in delta.items():  # one call per sync in practice; see llm_cost_usd for sums
            self.llm_tokens[k] += v
        self.llm_usd += llm_cost_usd(getattr(llm, "model", ""), delta)

    def would_exceed(self, extra_usd: float = 0.0) -> bool:
        """True if spending extra_usd more would leave less than the debrief reserve under the cap."""
        return self.total_usd + extra_usd + self.reserve_usd > self.cap_usd

    def headroom_usd(self) -> float:
        """What is left under the cap, reserve included (the debrief spends from this)."""
        return max(0.0, self.cap_usd - self.total_usd)

    def tts_cost(self, text: str) -> float:
        return len(text) / 1000 * TTS_USD_PER_1K_CHARS

    @staticmethod
    def stt_cost(seconds: float) -> float:
        return max(0.0, seconds) / 60 * STT_USD_PER_MINUTE

    def to_dict(self) -> dict:
        return {"cap_usd": self.cap_usd, "total_usd": round(self.total_usd, 4),
                "stt_seconds": round(self.stt_seconds, 1), "stt_usd": round(self.stt_usd, 4),
                "tts_chars": self.tts_chars, "tts_usd": round(self.tts_usd, 4),
                "llm_usd": round(self.llm_usd, 4), "llm_tokens": dict(self.llm_tokens)}


def new_session_id() -> str:
    return f"mock-{uuid.uuid4().hex[:12]}"

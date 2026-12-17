"""Shared constants and small data types for the mock-interview package."""

from dataclasses import dataclass

LEVELS = ("intern", "junior", "mid", "senior")
ROUNDS = ("behavioral", "technical", "mixed", "live_coding")
GROUNDINGS = ("knowledge", "hypothetical", "views", "experience")

# Why a session ended
COMPLETED = "completed"
TIME_LIMIT = "time_limit"
COST_CAP = "cost_cap"
STOPPED = "stopped"


@dataclass(frozen=True)
class WordTiming:
    """When a word is spoken, in seconds from the start of that utterance (drives lip sync and captions)."""
    word: str
    start: float
    end: float


@dataclass
class Turn:
    """One thing said in the session, in order. Times are seconds since the session started."""
    speaker: str          # "interviewer" | "candidate"
    kind: str             # intro | main | followup | wrapup | answer
    text: str
    start: float
    end: float
    question_index: int | None = None


@dataclass
class Answer:
    """What the candidate said in reply to one prompt (a main question or a follow-up)."""
    question_index: int
    prompt: str
    is_followup: bool
    text: str
    spoken_s: float       # seconds of actual speech

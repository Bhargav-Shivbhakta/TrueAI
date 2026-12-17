"""Data passed between the live pipeline stages."""

from dataclasses import dataclass

INTERVIEWER = "interviewer"
CANDIDATE = "candidate"


@dataclass
class TranscriptEvent:
    """One piece of transcript from speech-to-text. Times are seconds since session start."""
    speaker: str
    text: str
    start: float
    end: float
    is_final: bool = True        # provider won't revise this text any more
    speech_final: bool = False   # provider detected the end of the speaker's turn


@dataclass
class Utterance:
    """A complete turn by one speaker."""
    speaker: str
    text: str
    start: float
    end: float

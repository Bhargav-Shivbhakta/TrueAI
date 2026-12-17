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


CAPTURE_REQUEST, UPLOAD_REQUEST = "capture", "upload"
PASTE_IMAGE_REQUEST, PASTE_TEXT_REQUEST = "paste_image", "paste_text"


@dataclass
class CodingRequest:
    """The UI asks for coding help. `kind` says how the problem gets in:

    capture      - the capture button or hotkey was pressed (captures the chosen window only)
    upload       - `path` is a photo or screenshot picked by the user
    paste_image  - take the image currently on the clipboard
    paste_text   - `text` is the pasted problem statement
    For the image kinds, `text` may carry a short note typed next to the picture.
    """
    kind: str
    path: str | None = None
    text: str = ""
    language: str | None = None   # None = Python

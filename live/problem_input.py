"""Every way a coding problem gets in, all producing the same ProblemInput.

Inputs: a capture (live/capture.py), an uploaded photo or file, an image pasted from the clipboard,
and pasted problem text. Images go through live/imaging.py (type sniffed from bytes, metadata
stripped, downscaled, size capped) and are kept on the laptop until they go to Claude.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from copilot_core import config

from .imaging import ImageRejected, ProcessedImage, process_image

CAPTURE, UPLOAD, CLIPBOARD, TEXT = "capture", "upload", "clipboard", "text"


@dataclass(frozen=True)
class ProblemInput:
    source: str                       # capture | upload | clipboard | text
    image: ProcessedImage | None = None
    text: str = ""                    # pasted problem text, or optional notes typed next to an image

    def __post_init__(self):
        if self.image is None and not self.text.strip():
            raise ValueError("A problem needs a picture or some text.")


class ClipboardReader(Protocol):
    def read_image(self) -> bytes | None: ...  # encoded image bytes, or None if the clipboard holds no image


class FakeClipboard:
    def __init__(self, image: bytes | None = None):
        self.image = image
        self.reads = 0

    def read_image(self) -> bytes | None:
        self.reads += 1
        return self.image


class SystemClipboard:
    """Windows and macOS clipboard via Pillow (no extra dependency)."""

    def read_image(self) -> bytes | None:
        import io

        from PIL import ImageGrab
        got = ImageGrab.grabclipboard()
        if got is None:
            return None
        if isinstance(got, list):  # a copied file: use its bytes if it is a picture
            return Path(got[0]).read_bytes() if got else None
        buf = io.BytesIO()
        got.save(buf, "PNG")
        return buf.getvalue()


def from_capture(image: ProcessedImage, note: str = "") -> ProblemInput:
    return ProblemInput(CAPTURE, image=image, text=note.strip())


def from_bytes(data: bytes, source: str = UPLOAD, note: str = "") -> ProblemInput:
    return ProblemInput(source, image=process_image(data), text=note.strip())


def from_file(path: str | Path, note: str = "") -> ProblemInput:
    """Photo or screenshot from disk. The type comes from the bytes, so a wrong extension is harmless."""
    p = Path(path)
    if not p.is_file():
        raise ImageRejected(f"We could not find {p.name}. Pick the file again.")
    if p.stat().st_size > config.UPLOAD_MAX_BYTES:
        raise ImageRejected(f"{p.name} is over {config.UPLOAD_MAX_BYTES // 1_000_000} MB. Use a screenshot instead.")
    return from_bytes(p.read_bytes(), UPLOAD, note)


def from_clipboard(reader: ClipboardReader, note: str = "") -> ProblemInput:
    data = reader.read_image()
    if not data:
        raise ImageRejected("There is no picture on the clipboard. Copy a screenshot first, or paste the text.")
    return from_bytes(data, CLIPBOARD, note)


def from_text(text: str) -> ProblemInput:
    text = (text or "").strip()
    if not text:
        raise ValueError("Paste the problem text first.")
    if len(text) > config.PROBLEM_TEXT_MAX_CHARS:
        raise ValueError(f"That is over {config.PROBLEM_TEXT_MAX_CHARS:,} characters. "
                         "Paste only the problem statement.")
    return ProblemInput(TEXT, text=text)

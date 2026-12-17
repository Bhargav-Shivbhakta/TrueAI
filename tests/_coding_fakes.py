"""Shared fakes and image builders for the live-coding tests (no OS, no network)."""

import io

from PIL import Image

from live.capture import FakeCaptureBackend, WindowRef
from live.consent import ConsentLog


def make_image(size=(400, 300), fmt="PNG", exif=False, mode="RGB", color=(30, 60, 90)) -> bytes:
    img = Image.new(mode, size, color if mode == "RGB" else None)
    kwargs = {}
    if exif:
        ex = Image.Exif()
        ex[0x010F] = "SecretPhoneMaker"      # Make
        ex[0x0110] = "SecretModel"           # Model
        ex[0x8825] = {1: "N", 2: (32.0, 45.0, 0.0)}  # GPS block
        kwargs["exif"] = ex.tobytes()
    buf = io.BytesIO()
    img.save(buf, fmt, **kwargs)
    return buf.getvalue()


def noisy_image(size=(1200, 900)) -> bytes:
    import os
    img = Image.frombytes("RGB", size, os.urandom(size[0] * size[1] * 3))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


WINDOWS = [
    WindowRef(1, "Inbox - Mail", "outlook.exe", (0, 0, 800, 600)),
    WindowRef(2, "Two Sum - LeetCode - Google Chrome", "chrome.exe", (0, 0, 1000, 700)),
    WindowRef(3, "Zoom Meeting", "Zoom.exe", (100, 100, 900, 700)),
]


def backend(**kw) -> FakeCaptureBackend:
    return FakeCaptureBackend(WINDOWS, window_image=make_image((2000, 1200)), screen_image=make_image((2560, 1440)),
                              **kw)


def consent(tmp_path, session_id="s1", accepted=True) -> ConsentLog:
    log = ConsentLog(tmp_path / "consent.jsonl")
    if accepted:
        log.record(session_id, True)
    return log


class FakeCodingLLM:
    """Stands in for Opus 5.5; records what it was sent."""

    def __init__(self, tokens=("## Problem\n", "Find two numbers.\n", "## Code\n", "```python\npass\n```")):
        self.tokens, self.last = tokens, None

    def stream(self, system, content, max_tokens=800):
        self.last = (system, content, max_tokens)
        yield from self.tokens

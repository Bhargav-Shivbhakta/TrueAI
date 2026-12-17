"""The two engines the bridge can run on: demo (scripted, no network) and real (providers, microphone, screen).

The bridge only talks to the Engine protocol, so every handler is tested against the demo engine and the real one
differs only in the parts listed here.
"""

import os
import queue
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from live.capture import CaptureBackend, FakeCaptureBackend, WindowRef
from live.detector import QuestionDetector
from live.events import Utterance
from live.problem_input import ClipboardReader
from live.session import LiveSession
from mock_interview.fakes import FakeFastLLM, FakeTopLLM
from mock_interview.listener import Listener
from mock_interview.voice import Persona, Voice

from . import fakes
from .backend_client import SessionCredentials
from .protocol import BridgeError
from .realtime import MicListener, MicPipeline, PlaybackPacedVoice

DEMO_WINDOWS = [
    WindowRef(1, "Inbox - Mail", "mail", (0, 0, 800, 600)),
    WindowRef(2, "Two Sum - LeetCode - Google Chrome", "chrome", (0, 0, 1000, 700)),
    WindowRef(3, "Zoom Meeting", "zoom", (100, 100, 900, 700)),
]


class LiveFeed(Protocol):
    """Whatever turns the call's audio into utterances for the session. Started once, stopped once."""
    def start(self, session: LiveSession, on_status: Callable[[str], None]) -> None: ...
    def stop(self) -> None: ...
    def pause(self, paused: bool) -> None: ...


@dataclass
class MockParts:
    voice: Voice
    listener: Listener
    clock: Callable[[], float]
    fast_llm: object
    top_llm: object
    mic: MicPipeline | None = None          # real engine: the app streams the microphone into this
    close: Callable[[], None] = lambda: None


class Engine(Protocol):
    name: str
    def detector(self) -> QuestionDetector: ...
    def answer_llm(self) -> object: ...
    def coding_llm(self) -> object: ...
    def capture_backend(self) -> CaptureBackend: ...
    def clipboard(self) -> ClipboardReader | None: ...
    def live_feed(self, keys: SessionCredentials) -> LiveFeed: ...
    def mock_parts(self, persona: Persona, keys: SessionCredentials,
                   on_heard: Callable[[str, bool], None], on_status: Callable[[str], None]) -> MockParts: ...
    def audio_status(self) -> dict: ...
    def import_resume(self, path: Path) -> dict: ...
    def import_project(self, source: str, profile: dict) -> dict: ...


def _status(state: str, label: str, message: str = "") -> dict:
    return {"state": state, "label": label, "message": message}


class _DemoLiveFeed:
    def __init__(self, speed: float):
        self.feed = fakes.DemoFeed(speed=speed)
        self._stop, self._paused = threading.Event(), threading.Event()
        self._thread: threading.Thread | None = None

    def start(self, session: LiveSession, on_status: Callable[[str], None]) -> None:
        def handle(utt: Utterance) -> None:
            session.handle_utterance(utt)
        self._thread = threading.Thread(
            target=lambda: self.feed.run(handle, self._stop.is_set, self._paused.is_set), daemon=True,
            name="demo-feed")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)

    def pause(self, paused: bool) -> None:
        self._paused.set() if paused else self._paused.clear()


class FakeEngine:
    """Demo mode: scripted interviewer, canned answers, a pretend screen. Same code paths as the real engine."""
    name = "fake"

    def __init__(self, speed: float | None = None, token_delay_s: float | None = None):
        env = os.getenv("TRUEAI_DEMO_SPEED")
        self.speed = speed if speed is not None else (float(env) if env else 4.0)
        self.token_delay_s = token_delay_s if token_delay_s is not None else 0.02

    def detector(self) -> QuestionDetector:
        return QuestionDetector(None)

    def answer_llm(self):
        return fakes.FakeStreamLLM(self.token_delay_s)

    def coding_llm(self):
        return fakes.FakeStreamLLM(self.token_delay_s)

    def capture_backend(self) -> CaptureBackend:
        return FakeCaptureBackend(DEMO_WINDOWS, window_image=_demo_png(), screen_image=_demo_png())

    def clipboard(self) -> ClipboardReader | None:
        from live.problem_input import FakeClipboard
        return FakeClipboard(_demo_png())

    def live_feed(self, keys: SessionCredentials) -> LiveFeed:
        return _DemoLiveFeed(self.speed)

    def mock_parts(self, persona, keys, on_heard, on_status) -> MockParts:
        clock = fakes.PacedClock(self.speed)
        return MockParts(fakes.DemoVoice(on_speak=lambda _t, secs: clock.advance(secs)), fakes.PacedListener(clock),
                         clock, FakeFastLLM(), FakeTopLLM())

    def audio_status(self) -> dict:
        return {"interviewer": _status("working", "Zoom (demo)"), "mic": _status("working", "Headset (demo)")}


    def import_resume(self, path: Path) -> dict:
        from . import demo
        return {**demo.PROFILE, "confirmed_by_user": False}

    def import_project(self, source: str, profile: dict) -> dict:
        from . import demo
        name = source.rstrip("/").split("/")[-1] or "New project"
        return {**demo.PORTFOLIO, "id": name.lower().replace(" ", "-"), "name": name.replace("-", " ").title(),
                "confirmed_by_user": False, "needs_confirmation": ["How many people used it?"],
                "source": {"repo": source, "files_read": 20, "candidate_commits": 12}}


def _demo_png() -> bytes:
    import io

    from PIL import Image, ImageDraw
    img = Image.new("RGB", (800, 500), (251, 251, 249))
    d = ImageDraw.Draw(img)
    d.text((24, 24), "Two Sum: return the indices of two numbers that add up to the target.", fill=(28, 39, 51))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


class RealEngine:
    """Real providers. Needs the user's keys (from the backend), the optional `capture` extra, and on Windows
    the `windows` extra. Live audio capture exists for Windows only; macOS system-audio capture is not built yet."""
    name = "real"

    def __init__(self, platform: str | None = None):
        self.platform = platform or sys.platform

    def _llm(self, model: str | None = None):
        from copilot_core.llm import LLM
        try:
            return LLM(model=model)
        except Exception:
            raise BridgeError("no_ai_key", "TrueAI can't reach the AI service yet. Sign in again or restart the "
                              "app. Your profile and hours are untouched.") from None

    def detector(self) -> QuestionDetector:
        from copilot_core import config
        return QuestionDetector(self._llm(config.MODEL_FAST))

    def answer_llm(self):
        return self._llm()

    def coding_llm(self):
        from copilot_core import config
        return self._llm(config.MODEL_CODING)

    def capture_backend(self) -> CaptureBackend:
        from live.capture import default_backend
        try:
            return default_backend()
        except ImportError:
            raise BridgeError("capture_unavailable", "Screen capture isn't installed in this build. Reinstall TrueAI "
                              "or paste the problem text instead.") from None

    def clipboard(self) -> ClipboardReader | None:
        from live.problem_input import SystemClipboard
        return SystemClipboard()

    def live_feed(self, keys: SessionCredentials) -> LiveFeed:
        if self.platform != "win32":
            raise BridgeError("audio_unavailable", "Live listening needs the interviewer's audio from your computer, "
                              "and that isn't built for this system yet. Coding help and mock interviews work.")
        from .engine_os import WindowsLiveFeed
        return WindowsLiveFeed(keys.token("deepgram"))

    def mock_parts(self, persona, keys, on_heard, on_status) -> MockParts:
        import time

        from copilot_core import config
        from live.stt import DeepgramStream
        from mock_interview.voice import DeepgramAuraVoice
        sink: queue.Queue = queue.Queue()
        stt = DeepgramStream("candidate", api_key=keys.token("deepgram"), filler_words=True)
        pipeline = MicPipeline(stt, sink, on_status)
        listener = MicListener(sink, on_heard=on_heard)
        pipeline.start()
        voice = PlaybackPacedVoice(DeepgramAuraVoice(keys.token("deepgram")))
        return MockParts(voice, listener, time.monotonic, self._llm(config.MODEL_FAST), self._llm(), mic=pipeline,
                         close=lambda: (listener.close(), pipeline.stop()))

    def import_resume(self, path: Path) -> dict:
        from copilot_core.resume import parse_resume
        return parse_resume(self._llm(), path)

    def import_project(self, source: str, profile: dict) -> dict:
        from copilot_core.cards import generate_card
        from copilot_core.github_ingest import GitHubClient, fetch_local
        if source.startswith(("http://", "https://", "github.com")):
            bundle = GitHubClient().fetch(source, github_user=profile.get("github_username", ""))
        else:
            folder = Path(source).expanduser()
            if not folder.is_dir():
                raise BridgeError("invalid_input", "We couldn't find that folder. Check the path or paste a GitHub "
                                  "link instead.")
            bundle = fetch_local(folder, folder.name)
        return generate_card(self._llm(), bundle, profile)

    def audio_status(self) -> dict:
        if self.platform == "win32":
            from .engine_os import windows_audio_status
            return windows_audio_status()
        unknown = _status("unknown", "Not checked", "TrueAI checks this when you start.")
        return {"interviewer": _status("unavailable", "Not available on this system yet"), "mic": unknown}


def choose_engine(name: str | None = None) -> Engine:
    name = (name or os.getenv("TRUEAI_ENGINE") or "real").lower()
    if name == "fake":
        return FakeEngine()
    if name == "real":
        return RealEngine()
    raise ValueError(f"TRUEAI_ENGINE must be 'real' or 'fake', not '{name}'.")

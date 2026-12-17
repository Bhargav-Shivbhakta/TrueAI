"""Screen capture for live coding help: on demand only, one chosen window, processed on the laptop.

Rules enforced here:
- A capture happens only inside Capturer.trigger(), called when the user presses the button or hotkey.
  There is no timer, thread or loop in this module. Listing windows reads titles only, never pixels.
- Only the chosen window is captured. The whole screen is captured only after the user explicitly
  picks "whole screen" (choose_whole_screen); it is never a fallback.
- The consent gate must have been accepted for the session before every capture, and before window
  titles are listed (titles can show mail subjects, chat names and document names).
- Our own window is never hidden from capture: nothing here (or anywhere) asks the OS to exclude it.
"""

from dataclasses import dataclass, field
from typing import Protocol

from .consent import ConsentLog, require_consent
from .imaging import ProcessedImage, process_image
from .platforms import BROWSER, Candidate, rank_candidates, suggest_target


class CaptureError(RuntimeError):
    """Capture failed; the message says what to do next."""


class NoCaptureTarget(CaptureError):
    pass


@dataclass(frozen=True)
class WindowRef:
    id: int | str
    title: str
    process: str
    rect: tuple[int, int, int, int] = (0, 0, 0, 0)  # left, top, right, bottom in screen pixels


class CaptureBackend(Protocol):
    def list_windows(self) -> list[WindowRef]: ...
    def capture_window(self, window_id: int | str) -> bytes: ...   # PNG or JPEG bytes of that window only
    def capture_screen(self) -> bytes: ...                         # the whole primary screen


class FakeCaptureBackend:
    """Test double: serves canned windows and images and counts every capture."""

    def __init__(self, windows: list[WindowRef] | None = None, window_image: bytes = b"",
                 screen_image: bytes = b""):
        self.windows = list(windows or [])
        self.window_image, self.screen_image = window_image, screen_image
        self.list_calls = 0
        self.window_captures: list[int | str] = []
        self.screen_captures = 0

    def list_windows(self) -> list[WindowRef]:
        self.list_calls += 1
        return list(self.windows)

    def capture_window(self, window_id):
        if not any(w.id == window_id for w in self.windows):
            raise CaptureError("That window is closed or minimized. Open it and try again.")
        self.window_captures.append(window_id)
        return self.window_image

    def capture_screen(self) -> bytes:
        self.screen_captures += 1
        return self.screen_image


def default_backend() -> CaptureBackend:
    """The real backend for this OS (needs the optional `capture` extra: pip install -e .[capture])."""
    from .capture_os import MssBackend
    return MssBackend()


@dataclass
class Capturer:
    backend: CaptureBackend
    consent_log: ConsentLog
    session_id: str
    max_side: int | None = None
    max_bytes: int | None = None
    target: WindowRef | None = None
    whole_screen: bool = False
    target_source: str = ""  # "user" | "auto" | ""
    last_candidates: list[Candidate] = field(default_factory=list)

    # --- choosing what to capture (no pixels are read here) ---
    def windows(self) -> list[WindowRef]:
        require_consent(self.session_id, self.consent_log)
        return self.backend.list_windows()

    def candidates(self) -> list[tuple[Candidate, WindowRef]]:
        """Interview windows ranked best first, for the "which window?" picker."""
        wins = self.windows()
        ranked = rank_candidates([(w.title, w.process) for w in wins])
        self.last_candidates = ranked
        return [(c, wins[c.index]) for c in ranked]

    def choose_window(self, window: WindowRef) -> None:
        self.target, self.whole_screen, self.target_source = window, False, "user"

    def choose_whole_screen(self) -> None:
        """Explicit opt-in by the user. Never chosen automatically."""
        self.target, self.whole_screen, self.target_source = None, True, "user"

    def auto_select(self) -> WindowRef | None:
        """Auto-track the platform: pick the best interview window unless the user already chose.

        Re-run it (e.g. when the window list changes) to follow the platform to a new window. It only
        ever selects a recognised meeting or coding platform window, never a plain browser tab and never
        the whole screen, and never overrides a choice the user made.
        """
        if self.target_source == "user" and (self.whole_screen or self._still_open(self.target)):
            return self.target
        wins = self.windows()
        best = suggest_target([(w.title, w.process) for w in wins])
        if best is None or best.kind == BROWSER:  # a plain tab (mail, chat, docs) is never picked for the user
            self.target, self.target_source = None, ""
            return None
        self.target, self.whole_screen, self.target_source = wins[best.index], False, "auto"
        return self.target

    def _still_open(self, window: WindowRef | None) -> bool:
        return window is not None and any(w.id == window.id for w in self.windows())

    # --- the only place pixels are read ---
    def trigger(self) -> ProcessedImage:
        """Capture now. Called by the capture button or hotkey, never by a timer."""
        require_consent(self.session_id, self.consent_log)
        if self.target_source == "auto":
            # Re-check now: a browser window keeps its id when the user switches tabs, so the window picked
            # a minute ago may be showing their inbox. Only a window that is a platform *now* is captured.
            self.auto_select()
        if self.whole_screen:
            raw = self.backend.capture_screen()
        elif self.target is not None:
            raw = self.backend.capture_window(self.target.id)
        else:
            raise NoCaptureTarget("Pick the interview window to capture first (or choose whole screen).")
        return process_image(raw, self.max_side, self.max_bytes)

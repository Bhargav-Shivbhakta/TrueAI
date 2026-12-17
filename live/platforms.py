"""Find the interview and coding platforms among the open windows.

Pure functions over (window title, process name) pairs, so everything is testable without an OS.
Detection only ranks windows; it never captures anything. The user (or the app after the user
accepts the suggestion) chooses what is captured.
"""

import re
from dataclasses import dataclass

MEETING = "meeting"
CODING = "coding"
BROWSER = "browser"

BROWSER_PROCESSES = ("chrome", "msedge", "firefox", "safari", "brave", "arc", "opera", "vivaldi", "chromium",
                     "google chrome", "microsoft edge")
OWN_APP_TITLES = ("trueai",)  # our own window is never a capture candidate

# (platform, kind, native process names, title patterns). A native app window scores 100, a title match
# inside a browser tab 80, any other browser tab 10.
_RULES = (
    ("Zoom", MEETING, ("zoom.us", "zoom"), r"\bzoom (meeting|workplace|webinar)\b|\b- zoom\b"),
    ("Microsoft Teams", MEETING, ("ms-teams", "teams", "msteams"), r"\bmicrosoft teams\b"),
    ("Google Meet", MEETING, (), r"^meet\s[-\u2013\u2014]\s|\bgoogle meet\b|meet\.google\.com"),
    ("Webex", MEETING, ("webex", "ciscocollabhost", "webexhost", "atmgr"), r"\bwebex\b"),
    ("CoderPad", CODING, (), r"\bcoderpad\b"),
    ("HackerRank", CODING, (), r"\bhackerrank\b"),
    ("LeetCode", CODING, (), r"\bleetcode\b"),
    ("CodeSignal", CODING, (), r"\bcodesignal\b"),
    ("Codility", CODING, (), r"\bcodility\b"),
    ("Karat", CODING, (), r"\bkarat\b"),
    ("Replit", CODING, (), r"\breplit\b"),
)
_RULES = tuple((n, k, p, re.compile(t)) for n, k, p, t in _RULES)


@dataclass(frozen=True)
class Candidate:
    index: int      # position in the list that was passed in
    title: str
    process: str
    platform: str   # "Zoom", "LeetCode", ... or "Browser"
    kind: str       # meeting | coding | browser
    score: int


def _norm_process(process: str) -> str:
    p = (process or "").strip().lower().replace("\\", "/").rsplit("/", 1)[-1]
    return p[:-4] if p.endswith(".exe") else p


def _is_browser(proc: str) -> bool:
    # exact name, or a channel/edition of it ("google chrome canary", "brave browser"), but not "archive"
    return any(proc == b or proc.startswith(b + " ") for b in BROWSER_PROCESSES)


def classify(title: str, process: str) -> tuple[str, str, int] | None:
    """(platform, kind, score) for one window, or None if it is not worth offering."""
    t, proc = (title or "").strip().lower(), _norm_process(process)
    if not t:
        return None  # untitled helper frames are not the meeting itself
    browser = _is_browser(proc)
    if any(x in t for x in OWN_APP_TITLES) and not browser:
        return None
    for platform, kind, procs, pattern in _RULES:
        if not browser and proc in procs:
            return platform, kind, 100
        if browser and pattern.search(t):
            return platform, kind, 80
    return ("Browser", BROWSER, 10) if browser else None


def rank_candidates(windows: list[tuple[str, str]]) -> list[Candidate]:
    """All plausible interview windows, best first. Ties keep the original (usually z-order) order."""
    found = []
    for i, (title, process) in enumerate(windows):
        hit = classify(title, process)
        if hit:
            found.append(Candidate(i, title, process, *hit))
    return sorted(found, key=lambda c: (-c.score, c.index))


def suggest_target(windows: list[tuple[str, str]], prefer: str = CODING) -> Candidate | None:
    """The window to suggest capturing: a window of the preferred kind first, then the best of anything.

    For coding help the problem is on the coding platform (or the shared screen in the meeting app),
    so coding platforms win over meeting apps, and meeting apps win over a plain browser tab.
    """
    ranked = rank_candidates(windows)
    for c in ranked:
        if c.kind == prefer:
            return c
    return ranked[0] if ranked else None

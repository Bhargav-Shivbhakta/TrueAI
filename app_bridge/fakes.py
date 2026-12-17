"""Stand-ins for demo mode and tests: no network, no microphone, no screen.

Demo mode is for trying the screens. Every screen that uses it says so ("Demo mode"), so nobody mistakes the
scripted interviewer for a real one.
"""

import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

from live.events import INTERVIEWER, Utterance
from mock_interview.fakes import CANNED_ANSWERS, FakeClock, ScriptedListener
from mock_interview.listener import ListenResult
from mock_interview.voice import FakeVoice, Persona, SpeechChunk

LIVE_ANSWER = """I wrote through on every update, so the cache and the database changed together. \
[Project: Cache Service]
Changes outside the API came through a change feed that cleared those keys. [Project: Cache Service]
Every key expired after ten minutes, in case a clear was missed. [Resume]
Write-through costs a little write latency, in exchange for never serving stale reads. [General knowledge]"""

RPS_ANSWER = """Not in your profile: requests per second.
I didn't measure peak traffic, but I'd load-test it and watch p95 latency. [Honest answer]"""

CODING_ANSWER = """## Problem
Given a list of numbers and a target, return the positions of the two numbers that add up to the target.
## Questions to ask the interviewer
- Can the list have duplicates?
- Is there always exactly one answer?
## Approach
Brute force checks every pair, which is too slow for large lists. I would walk the list once and keep a map of
the numbers I have seen. For each number I look up target minus that number.
## Complexity
Brute force is O(n^2) time and O(1) space. The map version is O(n) time and O(n) space.
## Edge cases
- An empty list or one number.
- The same number twice, such as 3 and 3 for a target of 6.
## Code
```python
def two_sum(nums, target):
    seen = {}
    for i, n in enumerate(nums):
        if target - n in seen:
            return [seen[target - n], i]
        seen[n] = i
    return []
```
Dry run on [2, 7, 11, 15] with target 9: 2 goes in the map, then 7 finds 2 and returns [0, 1]."""

DEMO_QUESTIONS = [
    (2.0, "How did you keep the cache consistent when the database changed?"),
    (14.0, "How many requests per second did it handle?"),
]


class FakeStreamLLM:
    """Streams canned text word by word. Picks the coding help or the live answer from the system prompt."""

    model = "claude-opus-5-5"

    def __init__(self, delay_s: float = 0.0):
        self.delay_s = delay_s
        self.usage = {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0,
                      "cache_creation_input_tokens": 0}
        self.calls: list[tuple[str, list]] = []

    def stream(self, system, content, max_tokens=800) -> Iterator[str]:
        self.calls.append((system, content))
        if "live coding interview" in system:
            text = CODING_ANSWER
        else:
            last = content[-1]["text"] if content else ""
            text = RPS_ANSWER if "requests per second" in last else LIVE_ANSWER
        words = text.split(" ")
        for i, w in enumerate(words):
            if self.delay_s:
                time.sleep(self.delay_s)
            yield w + (" " if i < len(words) - 1 else "")


@dataclass
class DemoFeed:
    """Scripted interviewer questions, delivered in order at `speed` times real time (0 = instantly)."""
    speed: float = 1.0
    script: list[tuple[float, str]] = field(default_factory=lambda: list(DEMO_QUESTIONS))
    sleep: Callable[[float], None] = time.sleep

    def run(self, handle: Callable[[Utterance], None], stop: Callable[[], bool], paused: Callable[[], bool]) -> None:
        last = 0.0
        for at, text in self.script:
            wait = (at - last) / self.speed if self.speed else 0.0
            deadline_slices = max(1, int(wait / 0.1))
            for _ in range(deadline_slices):  # sleep in slices so stop is quick
                if stop():
                    return
                if wait:
                    self.sleep(wait / deadline_slices)
            last = at
            if stop():
                return
            if not paused():
                handle(Utterance(INTERVIEWER, text, at, at + 3.0))
        while not stop():  # stay "listening" until the user ends the session
            self.sleep(0.1 if self.speed else 0.01)


class PacedClock(FakeClock):
    """A fake clock that also sleeps, so a demo interview runs `speed` times faster than real time."""

    def __init__(self, speed: float, sleep: Callable[[float], None] = time.sleep):
        super().__init__()
        self.speed, self._sleep = speed, sleep

    def advance(self, seconds: float) -> None:
        super().advance(seconds)
        if self.speed:
            self._sleep(seconds / self.speed)


class PacedListener(ScriptedListener):
    def __init__(self, clock: PacedClock):
        super().__init__(clock, CANNED_ANSWERS)

    def listen(self, max_s: float, start_s: float | None = None) -> ListenResult:
        return super().listen(max_s, start_s)


class DemoVoice(FakeVoice):
    """Silent voice for demo mode: the words are on screen, nothing is spoken. Produces 24 kHz PCM silence."""

    def synthesize_stream(self, text: str, persona: Persona) -> Iterator[SpeechChunk]:
        for chunk in super().synthesize_stream(text, persona):
            yield SpeechChunk(b"\x00\x00" * 480 if chunk.audio else b"", chunk.words, chunk.final, chunk.duration_s)

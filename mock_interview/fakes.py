"""Fakes for tests and `python -m mock_interview run --fake`: no network, no audio, no real time."""

import json
import re
from collections.abc import Callable

from .listener import ListenResult

SAMPLE_PROFILE = """# Candidate profile
Name: Sample Candidate | Software engineer
- Software Engineer at Acme (2022-2024): built the billing API; cut p95 latency from 800 ms to 300 ms
## Project: Cache Service
Problem: slow repeated reads. My role: I built the cache layer and wrote its tests.
- I added a Redis cache that raised the hit rate to 92%"""

def _timed(text: str, wpm: int = 145) -> tuple[str, float]:
    return text, round(len(text.split()) * 60 / wpm, 1)


_RAW_ANSWERS = [
    ("Um, yeah, I worked on a few things, you know, it went fine, I mean, basically fine.", 9.0),
    ("At Acme last year our billing API was slow. My job was to get the p95 latency down. I added a Redis "
     "cache and wrote the tests for it. As a result p95 dropped from 800 ms to 300 ms and the hit rate was 92%.", 38.0),
    ("I would start by asking what the user needs, then break the problem down, because the trade-off is "
     "speed versus cost. First I would measure, then I would pick the simplest fix.", 24.0),
    ("It improved things a lot and we shipped it, and the team was happy about how it turned out in the end.", 14.0),
    ("I care about reliable systems and clear communication, and I want a team where I can keep learning "
     "from senior engineers while owning real work.", 20.0),
    ("The result was a 40 percent drop in errors over two weeks, which I measured with our dashboards.", 16.0),
]
CANNED_ANSWERS = [_timed(t) for t, _ in _RAW_ANSWERS]


class FakeClock:
    def __init__(self, start: float = 1000.0):
        self.t = start

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


class _FakeLLMBase:
    def __init__(self, model: str):
        self.model = model
        self.usage = {"input_tokens": 0, "output_tokens": 0,
                      "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
        self.calls: list[tuple[str, list]] = []

    def _bill(self, content: list, out: str) -> None:
        self.usage["input_tokens"] += sum(len(b.get("text", "")) for b in content) // 4
        self.usage["output_tokens"] += len(out) // 4


class FakeFastLLM(_FakeLLMBase):
    """Stands in for Haiku 5.5: follow-ups and generated questions from simple rules, or from `reply`."""

    def __init__(self, reply: Callable[[str, list], dict] | dict | None = None, fail: bool = False):
        super().__init__("claude-haiku-5-5")
        self.reply, self.fail = reply, fail

    def complete_json(self, system, content, max_tokens=150, retries=0):
        self.calls.append((system, content))
        if self.fail:
            raise RuntimeError("api down")
        if callable(self.reply):
            out = self.reply(system, content)
        elif self.reply is not None:
            out = self.reply
        elif "write interview questions" in system.lower():
            out = {"questions": [{"text": "How would you prioritise the first month in this role?",
                                  "grounding": "hypothetical"},
                                 {"text": "Tell me about a project that fits this job description.",
                                  "grounding": "experience"}]}
        else:
            text = " ".join(b.get("text", "") for b in content)
            out = {"followup": None if re.search(r"\d", text.split("Candidate:")[-1]) else
                   "What was the result, and how did you measure it?"}
        self._bill(content, json.dumps(out))
        return out


class FakeTopLLM(_FakeLLMBase):
    """Stands in for Opus 5.5: one stronger answer per question, sourced from SAMPLE_PROFILE."""

    def __init__(self, reply: dict | None = None, fail: bool = False):
        super().__init__("claude-opus-5-5")
        self.reply, self.fail = reply, fail

    def complete_json(self, system, content, max_tokens=6000, retries=1):
        self.calls.append((system, content))
        if self.fail:
            raise RuntimeError("api down")
        if self.reply is not None:
            out = self.reply
        else:
            body = content[-1]["text"]
            idx = [int(i) for i in re.findall(r"^\[(\d+)\]", body, re.MULTILINE)]
            out = {"overall": "Clear on structure when you used a story; add numbers earlier.",
                   "answers": [{"index": i, "feedback": "Lead with the result, then show how you got there.",
                                "stronger_answer": "The billing API was slow. [Experience: Acme]\n"
                                                   "I added a Redis cache. [Project: Cache Service]\n"
                                                   "p95 latency fell from 800 ms to 300 ms. [Experience: Acme]"}
                               for i in idx]}
        self._bill(content, json.dumps(out))
        self.usage["cache_creation_input_tokens"] += len(content[0].get("text", "")) // 4
        return out


class ScriptedListener:
    """Plays canned answers and advances the fake clock by the time each one takes."""

    def __init__(self, clock: FakeClock, answers=CANNED_ANSWERS, silence_s: float = 3.0):
        self.clock, self.answers, self.silence_s, self.i = clock, answers, silence_s, 0

    def listen(self, max_s: float, start_s: float | None = None) -> ListenResult:
        text, spoken = self.answers[self.i % len(self.answers)]
        self.i += 1
        needed = spoken + self.silence_s
        if needed > max_s:   # the time limit arrives mid-answer
            cut = max(0.0, max_s - 0.0)
            words = text.split()
            keep = max(0, int(len(words) * min(1.0, cut / max(spoken, 1e-9))))
            self.clock.advance(cut)
            return ListenResult(" ".join(words[:keep]), min(spoken, cut), cut, cut_off=True)
        self.clock.advance(needed)
        return ListenResult(text, spoken, needed)

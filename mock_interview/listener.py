"""Listening to the candidate: turn transcript events into one finished answer.

An answer ends after `silence_s` of quiet (longer than the live engine's 0.6 s, because people pause to think
mid-answer), when the answer reaches its time limit, or when the transcript ends.
"""

import dataclasses
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Protocol

from live.events import TranscriptEvent
from live.segmenter import UtteranceSegmenter

ANSWER_SILENCE_S = 3.0


@dataclass
class ListenResult:
    text: str
    spoken_s: float       # seconds from the first word to the last
    listened_s: float     # seconds the microphone stream was open (what speech-to-text bills for)
    cut_off: bool = False  # stopped by the time limit, not by silence


class Listener(Protocol):
    def listen(self, max_s: float, start_s: float | None = None) -> ListenResult:
        """Wait for one answer. start_s: session time the interviewer stopped speaking (None: carry on from
        the end of the previous answer). The answer may hold words said over the end of the question."""
        ...


class TranscriptListener:
    """Reads candidate TranscriptEvents (session-time stamps) and uses the live UtteranceSegmenter's pause rule.

    The provider's own end-of-speech flag is ignored here: it fires after 0.6 s, far too early for an answer.
    """

    def __init__(self, events: Iterable[TranscriptEvent], silence_s: float = ANSWER_SILENCE_S, start_at: float = 0.0):
        self._events: Iterator[TranscriptEvent] = iter(events)
        self.silence_s = silence_s
        self._carry: TranscriptEvent | None = None
        self._cursor = start_at  # session time of the end of the previous listen

    def listen(self, max_s: float, start_s: float | None = None) -> ListenResult:
        seg = UtteranceSegmenter(pause=self.silence_s)
        first, last = None, None
        opened = self._cursor  # the stream has been open (and billed) since the end of the previous answer
        listen_from = max(self._cursor, start_s) if start_s is not None else self._cursor
        deadline = listen_from + max_s  # the time limit runs from the end of the question, not the last answer
        text = ""
        cut = False
        while True:
            ev = self._carry or next(self._events, None)
            self._carry = None
            if ev is None:
                break
            if ev.start >= deadline:
                self._carry, cut = ev, True
                break
            ev = dataclasses.replace(ev, speech_final=False)
            done = seg.feed(ev)
            if done:  # a long pause came before this event: the answer is finished, this belongs to the next one
                self._carry = ev
                text = done[0].text
                break
            if ev.is_final and ev.text.strip():
                first = ev.start if first is None else first
                last = ev.end
        if not text:
            flushed = seg.flush_all()
            text = flushed[0].text if flushed else ""
        spoken = 0.0 if first is None or last is None else max(0.0, last - first)
        end = min(deadline, max(listen_from, last if last is not None else listen_from) + self.silence_s) \
            if not cut else deadline
        listened = max(0.0, end - opened)
        self._cursor = end
        return ListenResult(text.strip(), spoken, listened, cut_off=cut)

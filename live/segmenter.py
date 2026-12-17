"""Turns streaming transcript events into complete utterances.

An utterance ends when the provider signals end of speech, or when the speaker has been
quiet for `pause` seconds (default 0.6 s, the latency budget's detection window).
"""

from .events import TranscriptEvent, Utterance


class UtteranceSegmenter:
    def __init__(self, pause: float = 0.6):
        self.pause = pause
        self._buf: dict[str, list[TranscriptEvent]] = {}

    def feed(self, ev: TranscriptEvent) -> list[Utterance]:
        """Add one event; return any utterances it completed."""
        done = []
        buf = self._buf.setdefault(ev.speaker, [])
        if buf and ev.start - buf[-1].end >= self.pause:
            done.extend(self._flush(ev.speaker))
            buf = self._buf.setdefault(ev.speaker, [])
        if ev.is_final and ev.text.strip():
            buf.append(ev)
        if ev.speech_final:
            done.extend(self._flush(ev.speaker))
        return done

    def tick(self, now: float) -> list[Utterance]:
        """Call regularly with the current session time; flushes speakers who went quiet."""
        done = []
        for speaker, buf in list(self._buf.items()):
            if buf and now - buf[-1].end >= self.pause:
                done.extend(self._flush(speaker))
        return done

    def flush_all(self) -> list[Utterance]:
        done = []
        for speaker in list(self._buf):
            done.extend(self._flush(speaker))
        return done

    def _flush(self, speaker: str) -> list[Utterance]:
        buf = self._buf.pop(speaker, [])
        if not buf:
            return []
        text = " ".join(e.text.strip() for e in buf).strip()
        return [Utterance(speaker=speaker, text=text, start=buf[0].start, end=buf[-1].end)]

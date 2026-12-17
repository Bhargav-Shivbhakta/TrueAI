"""Real-time listening for mock interviews: the user's microphone, streamed from the app, becomes one answer.

The webview captures the microphone (so macOS and Windows ask for permission in the same way) and sends 16 kHz
mono 16-bit chunks to the engine. MicPipeline streams them to speech-to-text; MicListener turns the transcript
into one finished answer per question, using wall-clock time.
"""

import asyncio
import queue
import threading
import time
from collections.abc import AsyncIterator, Callable

from live.events import TranscriptEvent
from mock_interview.listener import ANSWER_SILENCE_S, ListenResult

NO_SPEECH_S = 20.0   # nobody started talking: give up on this question instead of waiting two minutes
SLICE_S = 0.1


class MicListener:
    """Implements mock_interview.listener.Listener over a queue of TranscriptEvents (filled by MicPipeline)."""

    def __init__(self, source: "queue.Queue[TranscriptEvent | None]", clock: Callable[[], float] = time.monotonic,
                 silence_s: float = ANSWER_SILENCE_S, no_speech_s: float = NO_SPEECH_S,
                 on_heard: Callable[[str, bool], None] | None = None):
        self.source, self.clock = source, clock
        self.silence_s, self.no_speech_s = silence_s, no_speech_s
        self.on_heard = on_heard   # (text so far, is_final) for showing what the mic hears
        self.closed = False

    def _drain(self) -> None:
        """Anything heard before the question finished is the interviewer's voice leaking in, not an answer."""
        while True:
            try:
                self.source.get_nowait()
            except queue.Empty:
                return

    def listen(self, max_s: float, start_s: float | None = None) -> ListenResult:
        self._drain()
        opened = self.clock()
        deadline = opened + max(0.0, max_s)
        parts: list[str] = []
        first = last_activity = None
        cut = False
        while not self.closed:
            now = self.clock()
            if now >= deadline:
                cut = True
                break
            if first is None and now - opened >= self.no_speech_s:
                break
            if last_activity is not None and now - last_activity >= self.silence_s:
                break
            try:
                ev = self.source.get(timeout=min(SLICE_S, max(0.0, deadline - now)))
            except queue.Empty:
                continue
            if ev is None:
                self.closed = True
                break
            if ev.text.strip():
                first = first if first is not None else self.clock()
                last_activity = self.clock()
                if ev.is_final:
                    parts.append(ev.text.strip())
                if self.on_heard:
                    self.on_heard(" ".join([*parts, "" if ev.is_final else ev.text.strip()]).strip(), ev.is_final)
        end = self.clock()
        spoken = 0.0 if first is None or last_activity is None else max(0.0, last_activity - first)
        return ListenResult(" ".join(parts), round(spoken, 2), round(end - opened, 2), cut_off=cut)

    def close(self) -> None:
        self.closed = True


class MicPipeline:
    """Audio chunks in (from the app), TranscriptEvents out (into a MicListener's queue)."""

    def __init__(self, stt, sink: "queue.Queue[TranscriptEvent | None]", on_status: Callable[[str], None] | None = None,
                 max_retries: int = 3, backoff_s: float = 0.5):
        self.stt, self.sink, self.on_status = stt, sink, on_status
        self.max_retries, self.backoff_s = max_retries, backoff_s
        self._audio: queue.Queue[bytes | None] = queue.Queue()
        self._thread: threading.Thread | None = None
        self.errors: list[str] = []

    def start(self) -> None:
        self._thread = threading.Thread(target=lambda: asyncio.run(self._run()), daemon=True, name="mic-stt")
        self._thread.start()

    def feed(self, pcm: bytes) -> None:
        if pcm:
            self._audio.put(pcm)

    def stop(self) -> None:
        self._audio.put(None)
        if self._thread:
            self._thread.join(timeout=3)
        self.sink.put(None)

    async def _chunks(self) -> AsyncIterator[bytes]:
        loop = asyncio.get_running_loop()
        while True:
            chunk = await loop.run_in_executor(None, self._audio.get)
            if chunk is None:
                return
            yield chunk

    async def _run(self) -> None:
        for attempt in range(self.max_retries + 1):
            try:
                await self.stt.run(self._chunks(), self.sink.put)
                return
            except Exception as exc:  # network drop, provider error, bad key: say so, retry a few times
                msg = f"Your microphone audio was lost ({type(exc).__name__})"
                msg += f", reconnecting ({attempt + 1}/{self.max_retries})" if attempt < self.max_retries \
                    else ", gave up. Check your connection."
                self.errors.append(msg)
                if self.on_status:
                    self.on_status(msg)
                if attempt < self.max_retries:
                    await asyncio.sleep(self.backoff_s * (2 ** attempt))


class PlaybackPacedVoice:
    """Hands out speech at playback speed, so the interviewer waits for its own voice to finish before listening.

    A speech provider returns audio much faster than it plays. Without pacing the interview would start listening
    for the answer (and its silence timer) while the question was still coming out of the speakers.
    """

    def __init__(self, inner, sample_rate: int = 24_000, lead_s: float = 0.4,
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep):
        self.inner, self.rate, self.lead_s, self.clock, self.sleep = inner, sample_rate, lead_s, clock, sleep

    def synthesize_stream(self, text, persona):
        play_end = self.clock()
        for chunk in self.inner.synthesize_stream(text, persona):
            if chunk.audio:
                play_end = max(play_end, self.clock()) + len(chunk.audio) / 2 / self.rate
                wait = play_end - self.lead_s - self.clock()
                if wait > 0:
                    self.sleep(wait)
            elif chunk.final:
                wait = play_end - self.clock()
                if wait > 0:
                    self.sleep(wait)
            yield chunk

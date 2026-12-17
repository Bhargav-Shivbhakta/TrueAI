"""Real-time runner: two speech-to-text streams feed one session without blocking each other.

Transcript events go onto a queue; a ticker flushes utterances after a 0.6 s pause; each
utterance is handled in a worker thread so detection and answer streaming never stall the
transcript.
"""

import asyncio
import time
from collections.abc import AsyncIterator, Callable

from .consent import require_consent
from .events import CANDIDATE, INTERVIEWER, TranscriptEvent
from .segmenter import UtteranceSegmenter
from .session import LiveSession


async def start_live(session: LiveSession,
                     streams: dict[str, tuple[object, AsyncIterator[bytes]]],
                     on_transcript: Callable[[TranscriptEvent], None] | None = None,
                     stop: asyncio.Event | None = None,
                     tick_s: float = 0.1) -> LiveSession:
    """streams = {INTERVIEWER: (stt_stream, audio), CANDIDATE: (stt_stream, audio)}."""
    require_consent(session.session_id, session.consent_log)
    stop = stop or asyncio.Event()
    seg = UtteranceSegmenter()
    events: asyncio.Queue = asyncio.Queue()
    t0 = time.monotonic()
    session.started_at = session.clock()
    loop = asyncio.get_running_loop()

    def push(ev: TranscriptEvent):
        loop.call_soon_threadsafe(events.put_nowait, ev)

    stt_tasks = [asyncio.create_task(stt.run(audio, push)) for stt, audio in streams.values()]
    pending: set[asyncio.Task] = set()

    async def handle(utts):
        for utt in utts:
            task = asyncio.create_task(asyncio.to_thread(session.handle_utterance, utt))
            pending.add(task)
            task.add_done_callback(pending.discard)

    try:
        while not stop.is_set() and not (all(t.done() for t in stt_tasks) and events.empty()):
            try:
                ev = await asyncio.wait_for(events.get(), timeout=tick_s)
                if on_transcript:
                    on_transcript(ev)
                await handle(seg.feed(ev))
            except asyncio.TimeoutError:
                pass
            await handle(seg.tick(time.monotonic() - t0))
        await handle(seg.flush_all())
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
    finally:
        for t in stt_tasks:
            t.cancel()
        session.ended_at = session.clock()
    return session


__all__ = ["CANDIDATE", "INTERVIEWER", "start_live"]

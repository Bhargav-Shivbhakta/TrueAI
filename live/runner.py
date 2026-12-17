"""Real-time runner: two speech-to-text streams feed one session without blocking each other.

Transcript events go onto a queue; a ticker flushes utterances after a 0.6 s pause; each
utterance is handled in a worker thread so detection and answer streaming never stall the
transcript.
"""

import asyncio
import dataclasses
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
                     tick_s: float = 0.1,
                     on_status: Callable[[str], None] | None = None,
                     max_retries: int = 3,
                     backoff_s: float = 0.5) -> LiveSession:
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

    async def run_stt(speaker: str, stt, audio):
        """Reconnect a dropped stream a few times; if it stays down, tell the user instead of going quiet."""
        for attempt in range(max_retries + 1):
            # The provider's clock restarts at 0 on every new connection: shift onto session time.
            offset = 0.0 if attempt == 0 else time.monotonic() - t0

            def push_shifted(ev: TranscriptEvent, offset=offset):
                if offset:
                    ev = dataclasses.replace(ev, start=ev.start + offset, end=ev.end + offset)
                push(ev)

            try:
                await stt.run(audio, push_shifted)
                return
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # network drop, provider error, bad key
                who = "Interviewer" if speaker == INTERVIEWER else "Your mic"
                msg = f"{who} audio lost ({type(exc).__name__}: {exc})"
                if attempt < max_retries:
                    msg += f", reconnecting ({attempt + 1}/{max_retries})"
                else:
                    msg += ", gave up; check your connection"
                session.stt_errors.append(msg)
                if on_status:
                    on_status(msg)
                if attempt < max_retries:
                    await asyncio.sleep(backoff_s * (2 ** attempt))

    stt_tasks = [asyncio.create_task(run_stt(spk, stt, audio)) for spk, (stt, audio) in streams.items()]
    pending: set[asyncio.Task] = set()
    one_at_a_time = asyncio.Lock()  # answers never interleave; transcript keeps spoken order

    async def handle_in_order(utt):
        async with one_at_a_time:
            await asyncio.to_thread(session.handle_utterance, utt)

    async def handle(utts):
        for utt in utts:
            task = asyncio.create_task(handle_in_order(utt))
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
        # A stream's last words are queued for the next loop tick (call_soon_threadsafe); the loop above can
        # see "all streams done, queue empty" before they land. Let them land and keep them.
        await asyncio.sleep(0)
        while not events.empty():
            ev = events.get_nowait()
            if on_transcript:
                on_transcript(ev)
            await handle(seg.feed(ev))
        await handle(seg.flush_all())
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
    finally:
        for t in stt_tasks:
            t.cancel()
        session.ended_at = session.clock()
    return session


__all__ = ["CANDIDATE", "INTERVIEWER", "start_live"]

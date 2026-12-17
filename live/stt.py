"""Streaming speech-to-text. Audio goes straight from the device to the provider.

Deepgram Nova-3 over a WebSocket: we send 16 kHz mono 16-bit PCM and receive transcript
messages. `parse_deepgram` turns each message into a TranscriptEvent.
"""

import asyncio
import json
import os
from collections.abc import AsyncIterator, Callable
from urllib.parse import urlencode

from .events import TranscriptEvent

DEEPGRAM_URL = "wss://api.deepgram.com/v1/listen"
SAMPLE_RATE = 16_000


def deepgram_url(language: str = "en", endpointing_ms: int = 600, filler_words: bool = False) -> str:
    params = {
        "model": "nova-3", "language": language, "encoding": "linear16", "sample_rate": SAMPLE_RATE,
        "channels": 1, "interim_results": "true", "punctuate": "true", "smart_format": "true",
        "endpointing": endpointing_ms,  # provider-side end-of-speech, matches our 0.6 s budget
    }
    if filler_words:  # keep "um" and "uh" in the transcript (mock-interview filler counts need them)
        params["filler_words"] = "true"
    return f"{DEEPGRAM_URL}?{urlencode(params)}"


def parse_deepgram(message: str | dict, speaker: str, offset: float = 0.0) -> TranscriptEvent | None:
    """Convert one Deepgram 'Results' message into an event. Returns None for other messages."""
    msg = json.loads(message) if isinstance(message, str) else message
    if msg.get("type") != "Results":
        return None
    alts = msg.get("channel", {}).get("alternatives") or [{}]
    text = (alts[0].get("transcript") or "").strip()
    start = float(msg.get("start", 0.0)) + offset
    end = start + float(msg.get("duration", 0.0))
    is_final, speech_final = bool(msg.get("is_final")), bool(msg.get("speech_final"))
    if not text and not speech_final:
        return None
    return TranscriptEvent(speaker=speaker, text=text, start=start, end=end, is_final=is_final,
                           speech_final=speech_final)


class DeepgramStream:
    """One audio stream (interviewer or candidate) to Deepgram."""

    def __init__(self, speaker: str, api_key: str | None = None, connect: Callable | None = None,
                 keepalive_s: float = 4.0, filler_words: bool = False):
        self.speaker = speaker
        self.filler_words = filler_words
        self.keepalive_s = keepalive_s  # provider hangs up after ~10 s with no data
        self.api_key = api_key or os.getenv("DEEPGRAM_API_KEY")  # short-lived key minted per session
        self._connect = connect  # injectable for tests

    async def run(self, audio: AsyncIterator[bytes], on_event: Callable[[TranscriptEvent], None]) -> None:
        if not self.api_key:
            raise RuntimeError("No speech-to-text key: the app requests a short-lived key at session start.")
        connect = self._connect
        if connect is None:
            import websockets
            connect = websockets.connect
        headers = {"Authorization": f"Token {self.api_key}"}
        async with connect(deepgram_url(filler_words=self.filler_words), additional_headers=headers) as ws:
            loop = asyncio.get_running_loop()
            last_sent = [loop.time()]
            done_sending = asyncio.Event()

            async def sender():
                async for chunk in audio:
                    await ws.send(chunk)
                    last_sent[0] = loop.time()
                done_sending.set()
                await ws.send(json.dumps({"type": "CloseStream"}))

            async def keepalive():
                while not done_sending.is_set():
                    try:
                        await asyncio.wait_for(done_sending.wait(), timeout=self.keepalive_s / 2)
                    except asyncio.TimeoutError:
                        if loop.time() - last_sent[0] >= self.keepalive_s and not done_sending.is_set():
                            await ws.send(json.dumps({"type": "KeepAlive"}))
                            last_sent[0] = loop.time()

            async def receiver():
                async for message in ws:
                    ev = parse_deepgram(message, self.speaker)
                    if ev:
                        on_event(ev)

            ka = asyncio.create_task(keepalive())
            try:
                await asyncio.gather(sender(), receiver())
            finally:
                ka.cancel()

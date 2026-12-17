"""Windows-only engine parts (WASAPI loopback and microphone). Tested by hand on Windows, so left out of the CI
coverage number like live/audio_windows.py."""

import asyncio
import threading
from collections.abc import Callable

from live.events import CANDIDATE, INTERVIEWER
from live.runner import start_live
from live.session import LiveSession
from live.stt import DeepgramStream


def windows_audio_status() -> dict:
    try:
        from live.audio_windows import WindowsCapture
        cap = WindowsCapture()
        mic, loop = cap._devices()
        cap.pa.terminate()
        return {"interviewer": {"state": "working", "label": str(loop.get("name", "Computer sound")), "message": ""},
                "mic": {"state": "working", "label": str(mic.get("name", "Microphone")), "message": ""}}
    except Exception as exc:  # no device, no driver, or the microphone is blocked in Windows privacy settings
        msg = ("Windows may be blocking the microphone. Open Settings, Privacy, Microphone, and allow desktop apps."
               if "denied" in str(exc).lower() or "-9999" in str(exc) else "No audio device was found.")
        return {"interviewer": {"state": "problem", "label": "Not working", "message": msg},
                "mic": {"state": "problem", "label": "Not working", "message": msg}}


class WindowsLiveFeed:
    def __init__(self, deepgram_key: str):
        self.key = deepgram_key
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop: asyncio.Event | None = None
        self._thread: threading.Thread | None = None
        self._paused = False
        self._capture = None

    def start(self, session: LiveSession, on_status: Callable[[str], None]) -> None:
        from live.audio_windows import WindowsCapture

        async def main():
            self._loop, self._stop = asyncio.get_running_loop(), asyncio.Event()
            self._capture = WindowsCapture()
            interviewer, mine = self._capture.open()

            async def gate(audio):
                async for chunk in audio:
                    if not self._paused:
                        yield chunk
            streams = {INTERVIEWER: (DeepgramStream(INTERVIEWER, self.key), gate(interviewer)),
                       CANDIDATE: (DeepgramStream(CANDIDATE, self.key), gate(mine))}
            try:
                await start_live(session, streams, stop=self._stop, on_status=on_status)
            finally:
                self._capture.close()

        self._thread = threading.Thread(target=lambda: asyncio.run(main()), daemon=True, name="live-audio")
        self._thread.start()

    def stop(self) -> None:
        if self._loop is not None and self._stop is not None:
            self._loop.call_soon_threadsafe(self._stop.set)   # asyncio.Event is not thread-safe
        if self._thread is not None:
            self._thread.join(timeout=5)

    def pause(self, paused: bool) -> None:
        self._paused = paused

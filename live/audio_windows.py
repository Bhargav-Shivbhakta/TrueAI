"""Windows audio capture: interviewer = system audio (WASAPI loopback), candidate = microphone.

Hardware code: tested by hand on Windows, so it is left out of the CI coverage number.
Install with:  pip install -e .[windows]
"""

import asyncio
from collections.abc import AsyncIterator

from .audio import to_16k_mono


class WindowsCapture:
    def __init__(self, chunk_ms: int = 50):
        import pyaudiowpatch as pyaudio
        self.pyaudio = pyaudio
        self.pa = pyaudio.PyAudio()
        self.chunk_ms = chunk_ms
        self.streams = []

    def _devices(self):
        mic = self.pa.get_default_input_device_info()
        loop = self.pa.get_default_wasapi_loopback()
        return mic, loop

    def open(self) -> tuple[AsyncIterator[bytes], AsyncIterator[bytes]]:
        """Returns (interviewer_audio, candidate_audio) as async iterators of 16 kHz mono chunks."""
        loop_q: asyncio.Queue = asyncio.Queue()
        mic_q: asyncio.Queue = asyncio.Queue()
        event_loop = asyncio.get_running_loop()
        mic, loopback = self._devices()
        for device, q in ((loopback, loop_q), (mic, mic_q)):
            channels = max(1, min(2, int(device["maxInputChannels"]) or 2))
            rate = int(device["defaultSampleRate"])
            frames = int(rate * self.chunk_ms / 1000)

            def callback(data, frame_count, info, status, q=q, channels=channels, rate=rate):
                event_loop.call_soon_threadsafe(q.put_nowait, to_16k_mono(data, channels, rate))
                return (None, self.pyaudio.paContinue)

            stream = self.pa.open(format=self.pyaudio.paInt16, channels=channels, rate=rate, input=True,
                                  input_device_index=device["index"], frames_per_buffer=frames,
                                  stream_callback=callback)
            stream.start_stream()
            self.streams.append((stream, q))
        return self._iterate(loop_q), self._iterate(mic_q)

    @staticmethod
    async def _iterate(q: asyncio.Queue):
        while True:
            chunk = await q.get()
            if chunk is None:
                return
            yield chunk

    def close(self):
        for stream, q in self.streams:
            stream.stop_stream()
            stream.close()
            q.put_nowait(None)
        self.pa.terminate()

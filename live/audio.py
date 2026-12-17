"""Audio helpers: convert captured audio into the 16 kHz mono 16-bit PCM that speech-to-text expects.

Device capture itself is platform code (live/audio_windows.py now; macOS through the
desktop app's ScreenCaptureKit layer in Phase 3).
"""

import numpy as np

TARGET_RATE = 16_000


def to_16k_mono(pcm: bytes, channels: int, rate: int) -> bytes:
    """Downmix to mono and resample to 16 kHz (linear interpolation; fine for speech)."""
    if not pcm:
        return b""
    x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    if channels > 1:
        x = x[: len(x) - len(x) % channels].reshape(-1, channels).mean(axis=1)
    if rate != TARGET_RATE and len(x) > 1:
        n = max(1, round(len(x) * TARGET_RATE / rate))
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x)
    return np.clip(x, -32768, 32767).astype(np.int16).tobytes()


def rms(pcm: bytes) -> float:
    """Loudness 0..1, used for the 'microphone is working' meter."""
    if not pcm:
        return 0.0
    x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    return float(np.sqrt(np.mean(x * x)))

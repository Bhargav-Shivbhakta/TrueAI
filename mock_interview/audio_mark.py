"""Machine-readable marking of AI-generated audio (EU AI Act Art. 50(2)).

Why not a Perth watermark: resemble-perth (MIT) would add a 37 MB neural model and a second network running on
the same two CPU cores as the voice, and the project is retired (Aug 2026). Instead every audio object we produce
carries the marking in the form that fits where it lives:

* the live stream: every `SpeechChunk` has `ai_generated=True` (voice.py), so players and any recorder see it;
* a saved file: `write_marked_wav` adds a standard RIFF `LIST/INFO` comment and a JSON `AIGN` chunk saying the
  speech is synthetic, which model made it and when. `read_mark` reads it back.

This is metadata, so re-encoding or stripping tags removes it; an in-band watermark that survives that is a
known gap, listed in docs/ and in the release checklist. The interviewer also says it is an AI in its first
sentence (Art. 50(1)).
"""

import json
import struct
from datetime import datetime, timezone
from pathlib import Path

GENERATOR = "TrueAI on-device voice (Kokoro-82M, Apache-2.0)"
COMMENT = "AI-generated synthetic speech. Not a real person."
CHUNK_ID = b"AIGN"


def mark_payload(persona: str | None = None, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    return {
        "ai_generated": True,
        "kind": "synthetic_speech",
        "generator": GENERATOR,
        "persona": persona,
        "created": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "regulation": "EU 2024/1689 Art. 50(2)",
    }


def _chunk(cid: bytes, data: bytes) -> bytes:
    pad = b"\x00" if len(data) % 2 else b""
    return cid + struct.pack("<I", len(data)) + data + pad


def _info(tag: bytes, text: str) -> bytes:
    return _chunk(tag, text.encode("utf-8") + b"\x00")


def wav_bytes(
    pcm16: bytes, sample_rate: int = 24_000, persona: str | None = None, now: datetime | None = None
) -> bytes:
    """A mono 16-bit WAV file holding `pcm16`, with the AI marking in its metadata."""
    fmt = struct.pack("<HHIIHH", 1, 1, sample_rate, sample_rate * 2, 2, 16)
    info = b"INFO" + _info(b"ICMT", COMMENT) + _info(b"ISFT", GENERATOR)
    payload = json.dumps(mark_payload(persona, now), sort_keys=True).encode("utf-8")
    body = b"WAVE" + _chunk(b"fmt ", fmt) + _chunk(b"LIST", info) + _chunk(CHUNK_ID, payload) + _chunk(b"data", pcm16)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def write_marked_wav(path: str | Path, pcm16: bytes, sample_rate: int = 24_000, persona: str | None = None) -> Path:
    path = Path(path)
    path.write_bytes(wav_bytes(pcm16, sample_rate, persona))
    return path


def read_mark(data: bytes | str | Path) -> dict | None:
    """The AI marking inside a WAV file (bytes or path), or None if it has none."""
    if not isinstance(data, bytes):
        data = Path(data).read_bytes()
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        return None
    pos = 12
    while pos + 8 <= len(data):
        cid, size = data[pos : pos + 4], struct.unpack("<I", data[pos + 4 : pos + 8])[0]
        if cid == CHUNK_ID:
            try:
                return json.loads(data[pos + 8 : pos + 8 + size].decode("utf-8"))
            except ValueError:
                return None
        pos += 8 + size + (size % 2)
    return None

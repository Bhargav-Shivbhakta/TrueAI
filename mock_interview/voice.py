"""Text-to-speech: a small protocol, a Deepgram Aura-2 adapter, the on-device voice (voice_local.py) and a fake.

`synthesize_stream(text, voice)` yields SpeechChunk objects. The first chunk carries word timings estimated
from the persona's pace so captions and lip sync can start at once. The last chunk carries the measured
audio length.

TODO(word timings): we could not confirm (2026-12-17) whether Deepgram's /v1/speak returns word timestamps.
Until someone checks the current docs, keep the pace-based estimate below; if it does, use the provider's
timings on the first chunk instead.

Aura-2 is the default. Deepgram's docs now call it the previous generation and recommend Flux TTS for new
work ($0.045 vs $0.030 per 1,000 characters, see pricing.py); moving means a new adapter and price constant.
"""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Protocol

from .models import WordTiming

AURA_URL = "https://api.deepgram.com/v1/speak"
AURA_SAMPLE_RATE = 24_000
AURA_MAX_CHARS = 1_500  # Aura accepts up to 2,000 characters per request; stay well under


@dataclass(frozen=True)
class Persona:
    id: str
    name: str
    role: str             # what the interviewer plays: "engineering manager"
    voice_id: str         # provider voice, e.g. an Aura-2 model name
    pace_wpm: int         # speaking pace used for timing estimates and the fake voice


# Voice ids are Aura-2 model names; all four confirmed in Deepgram's voice list on 2026-12-17.
PERSONAS = {
    p.id: p for p in (
        Persona("maya", "Maya", "engineering manager", "aura-2-thalia-en", 150),
        Persona("daniel", "Daniel", "senior team member", "aura-2-apollo-en", 140),
        Persona("priya", "Priya", "recruiter", "aura-2-andromeda-en", 160),
        Persona("marcus", "Marcus", "hiring manager", "aura-2-orion-en", 135),
    )
}


def get_persona(persona_id: str) -> Persona:
    if persona_id not in PERSONAS:
        raise KeyError(f"Unknown interviewer '{persona_id}'. Choose one of: {', '.join(PERSONAS)}.")
    return PERSONAS[persona_id]


@dataclass(frozen=True)
class SpeechChunk:
    audio: bytes = b""
    words: tuple[WordTiming, ...] = ()   # the first chunk carries the whole line's timings (estimated, or exact
    #                                      for the part already synthesized); LocalVoice repeats exact timings on
    #                                      the first chunk of each later sentence, with offsets from the line start
    final: bool = False
    duration_s: float | None = None      # set on the final chunk: measured length of the audio
    ai_generated: bool = True            # machine-readable AI marking (EU AI Act Art. 50(2)); never set to False


class Voice(Protocol):
    def synthesize_stream(self, text: str, persona: Persona) -> Iterator[SpeechChunk]: ...


def estimate_word_timings(text: str, pace_wpm: int, duration_s: float | None = None) -> tuple[WordTiming, ...]:
    """Spread words over the speech, weighting by length. With no duration, use the persona's pace."""
    words = text.split()
    if not words:
        return ()
    total = duration_s if duration_s is not None else len(words) * 60.0 / max(pace_wpm, 1)
    weights = [len(w.strip(".,!?;:")) + 1 for w in words]
    scale = total / sum(weights)
    out, t = [], 0.0
    for w, wt in zip(words, weights, strict=True):
        out.append(WordTiming(w, round(t, 3), round(t + wt * scale, 3)))
        t += wt * scale
    return tuple(out)


def split_for_tts(text: str, limit: int = AURA_MAX_CHARS) -> list[str]:
    """Break long text at sentence ends so each request stays under the provider's limit."""
    parts, cur = [], ""
    for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
        if cur and len(cur) + len(sentence) + 1 > limit:
            parts.append(cur)
            cur = ""
        cur = f"{cur} {sentence}".strip()
    if cur:
        parts.append(cur)
    return parts


class DeepgramAuraVoice:
    """Deepgram Aura-2 over HTTPS streaming. Audio is raw 16-bit PCM at 24 kHz, played as it arrives."""

    def __init__(self, api_key: str | None = None, post: Callable | None = None, chunk_bytes: int = 4096):
        import os
        self.api_key = api_key or os.getenv("DEEPGRAM_API_KEY")  # short-lived key minted per session
        self._post = post  # injectable for tests
        self.chunk_bytes = chunk_bytes

    def synthesize_stream(self, text: str, persona: Persona) -> Iterator[SpeechChunk]:
        if not self.api_key:
            raise RuntimeError("No text-to-speech key: the app requests a short-lived key at session start.")
        post = self._post
        if post is None:
            import requests
            post = requests.post
        params = {"model": persona.voice_id, "encoding": "linear16", "sample_rate": AURA_SAMPLE_RATE,
                  "container": "none"}
        total_bytes, first = 0, True
        for piece in split_for_tts(text):
            resp = post(AURA_URL, params=params, json={"text": piece}, stream=True, timeout=15,
                        headers={"Authorization": f"Token {self.api_key}"})
            if resp.status_code != 200:
                raise RuntimeError(f"Text-to-speech failed (HTTP {resp.status_code}). Check your connection.")
            for audio in resp.iter_content(self.chunk_bytes):
                if not audio:
                    continue
                total_bytes += len(audio)
                words = estimate_word_timings(text, persona.pace_wpm) if first else ()
                first = False
                yield SpeechChunk(audio, words)
        duration = total_bytes / (AURA_SAMPLE_RATE * 2)
        yield SpeechChunk(final=True, duration_s=duration)


def __getattr__(name: str):
    """`from mock_interview.voice import LocalVoice` still works; the class lives in voice_local.py so that
    importing this module never pulls in numpy-heavy or model code."""
    if name == "LocalVoice":
        from .voice_local import LocalVoice
        return LocalVoice
    raise AttributeError(name)


class FakeVoice:
    """No audio, no network: silent bytes whose length matches the estimated speaking time."""

    def __init__(self, on_speak: Callable[[str, float], None] | None = None):
        self.on_speak = on_speak  # lets a fake clock advance by the speaking time
        self.spoken: list[str] = []

    def synthesize_stream(self, text: str, persona: Persona) -> Iterator[SpeechChunk]:
        self.spoken.append(text)
        words = estimate_word_timings(text, persona.pace_wpm)
        duration = words[-1].end if words else 0.0
        yield SpeechChunk(b"\x00" * 64, words)
        if self.on_speak:
            self.on_speak(text, duration)
        yield SpeechChunk(final=True, duration_s=duration)

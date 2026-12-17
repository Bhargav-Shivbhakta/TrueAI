"""On-device interviewer voice: Kokoro-82M (Apache-2.0) running on the user's CPU.

Nothing leaves the laptop and nothing is downloaded at run time. Text goes through `Phonemizer` (misaki G2P without
espeak-ng plus our tech lexicon), then `Backend.synthesize` per sentence, so the first words are heard after one
sentence of work, not after the whole line.

What the caller gets per line, as `SpeechChunk`s (24 kHz, 16-bit mono PCM, the same shape as DeepgramAuraVoice):
  * first chunk: `words` for the whole line. The first sentence has exact timings (Kokoro's own duration
    predictions, from the torch backend or our ONNX export; else the sentence's measured length); later sentences
    are estimated at the speaker's measured rate and corrected by the `words` on the first chunk of each later
    sentence;
  * audio chunks of `chunk_bytes`, every one with ai_generated=True;
  * a final chunk with the measured duration.
"""

import logging
import re
from collections.abc import Iterator
from pathlib import Path

import numpy as np

from .local_backends import (
    CONFIG_FILE,
    MODEL_FILE,
    SAMPLE_RATE,
    Backend,
    OnnxBackend,
    TorchBackend,
    estimate_rest,
    word_timings,
)
from .local_g2p import Phonemizer, chunk_phonemized
from .models import WordTiming
from .voice import Persona, SpeechChunk

log = logging.getLogger(__name__)

# Persona id -> Kokoro voice pack (all American English; Kokoro has no Indian-English voice).
# Picked for a calm, clear, professional delivery; grades are Kokoro's published training-quality grades
# (VOICES.md), quoted from memory and to be re-checked against the model card by ear before launch.
LOCAL_VOICES = {
    "maya": "af_heart",  # engineering manager: warm, clear female (grade A)
    "daniel": "am_michael",  # senior team member: relaxed male
    "priya": "af_bella",  # recruiter: bright, brisk female (grade A-)
    "marcus": "am_fenrir",  # hiring manager: deeper, measured male
}
BASE_WPM = 150
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def local_voice_id(persona: Persona) -> str:
    try:
        return LOCAL_VOICES[persona.id]
    except KeyError:
        raise KeyError(
            f"No on-device voice for interviewer '{persona.id}'. Choose one of: {', '.join(LOCAL_VOICES)}."
        ) from None


def speed_for(persona: Persona) -> float:
    """Kokoro speed multiplier from the persona's pace, kept within a natural range."""
    return round(min(1.15, max(0.85, persona.pace_wpm / BASE_WPM)), 3)


def pcm16(audio: np.ndarray) -> bytes:
    return (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2").tobytes()


def open_backend(model_dir: str | Path, threads: int | None = None, prefer: str = "onnx") -> Backend:
    """Pick the backend from what is installed in `model_dir`.

    ONNX (onnxruntime, no PyTorch) is the shipping build and wins when both are present; the torch backend is the
    development path and is used when only `kokoro-v1_0.pth` is there, or when `prefer="torch"`.
    """
    d = Path(model_dir)
    onnx = sorted(d.glob("*.onnx"))
    voices = next(iter(sorted(d.glob("voices*.bin")) + sorted(d.glob("voices*.npz"))), None)
    has_onnx = bool(onnx and voices and (d / CONFIG_FILE).is_file())
    has_torch = (d / MODEL_FILE).is_file()
    if has_torch and (prefer == "torch" or not has_onnx):
        return TorchBackend(d, threads)
    if has_onnx:
        # prefer the int8 build when both are present: smaller and faster on CPU
        pick = next((f for f in onnx if "int8" in f.name), onnx[0])
        return OnnxBackend(pick, voices, d / CONFIG_FILE, threads)
    raise FileNotFoundError(
        f"No voice model found in {d}. Expected an .onnx file with config.json and a voices .bin, or {MODEL_FILE} "
        "with config.json and voices/. The model ships inside the app; reinstall it."
    )


class LocalVoice:
    def __init__(
        self,
        backend: Backend | None = None,
        model_dir: str | Path | None = None,
        phonemizer: Phonemizer | None = None,
        chunk_bytes: int = 4096,
        threads: int | None = None,
    ):
        if backend is None:
            if model_dir is None:
                raise ValueError("LocalVoice needs a backend or the folder that holds the voice model.")
            backend = open_backend(model_dir, threads)
        self.backend = backend
        self.phonemizer = phonemizer or Phonemizer()
        self.chunk_bytes = chunk_bytes
        self.unvoiced: set[str] = set()  # words that could not be sounded out so far (they are skipped)

    def synthesize_stream(self, text: str, persona: Persona) -> Iterator[SpeechChunk]:
        voice, speed = local_voice_id(persona), speed_for(persona)
        pieces = []
        for sentence in filter(None, _SENTENCE_END.split(text.strip())):
            p = self.phonemizer(sentence)
            if p.unvoiced:
                self.unvoiced.update(p.unvoiced)
                log.warning("Words skipped by the voice (not in the lexicon): %s", ", ".join(p.unvoiced))
            pieces.extend(c for c in chunk_phonemized(p) if c.phonemes)
        total_samples, first, offset = 0, True, 0.0
        for i, piece in enumerate(pieces):
            synth = self.backend.synthesize(piece.phonemes, voice, speed)
            exact = word_timings(piece.tokens, piece.phonemes, self.backend.vocab, synth, offset)
            words = exact
            if first:  # one chunk of lead time for lip sync: exact for this piece, estimated for the rest
                words = exact + self._estimate_rest(
                    pieces[i + 1 :], synth, piece, offset + len(synth.audio) / SAMPLE_RATE
                )
            data = pcm16(synth.audio)
            for pos in range(0, len(data), self.chunk_bytes):
                yield SpeechChunk(data[pos : pos + self.chunk_bytes], words if pos == 0 else ())
            first = False
            total_samples += len(synth.audio)
            offset += len(synth.audio) / SAMPLE_RATE
        yield SpeechChunk(final=True, duration_s=total_samples / SAMPLE_RATE)

    @staticmethod
    def _estimate_rest(rest, synth, piece, offset: float) -> tuple[WordTiming, ...]:
        rate = (len(synth.audio) / SAMPLE_RATE) / max(len(piece.phonemes), 1)
        out: list[WordTiming] = []
        for p in rest:
            est = estimate_rest(p.tokens, p.phonemes, rate, offset)
            out.extend(est)
            offset += (len(p.phonemes) + 1) * rate
        return tuple(out)

"""Kokoro-82M inference backends and word timing for the on-device voice.

Two backends share one small interface (`synthesize(phonemes, voice, speed) -> Synth`):

* `TorchBackend` runs the vendored `KModel` (mock_interview/_kokoro) from local files. It returns Kokoro's own
  per-phoneme duration predictions, so word timings for lip sync are exact.
* `OnnxBackend` runs an exported ONNX graph with onnxruntime: no torch, smaller and faster on CPU (int8). This is
  the shipping build. Our own export (tools/export_kokoro_onnx.py) also outputs the duration predictions, so word
  timings are exact; a graph with audio only (third-party exports) falls back to an estimate spread over the
  measured audio length.

Neither downloads anything: every file is a local path. onnxruntime's built-in telemetry is switched off before
it starts, and the Hugging Face libraries the torch path imports are put in offline mode.
"""

import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

from .local_g2p import MAX_PHONEMES, VoiceSetupError, token_spans
from .models import WordTiming

SAMPLE_RATE = 24_000
FRAMES_PER_SECOND = 40  # one duration frame = 600 samples at 24 kHz
MODEL_FILE = "kokoro-v1_0.pth"
CONFIG_FILE = "config.json"
MAX_PACK = 510  # voice packs hold one style vector per phoneme count 1..510


@dataclass
class Synth:
    audio: np.ndarray  # float32 mono, -1..1, 24 kHz
    durations: np.ndarray | None = None  # frames per input id including the start and end markers; None if unknown


class Backend(Protocol):
    vocab: dict[str, int]

    def synthesize(self, phonemes: str, voice: str, speed: float) -> Synth: ...


def encode(phonemes: str, vocab: dict[str, int]) -> tuple[list[int], str]:
    """Phonemes -> model input ids with start/end markers, plus the characters the model actually reads."""
    kept = "".join(c for c in phonemes if c in vocab)
    return [0, *(vocab[c] for c in kept), 0], kept


def _pack_index(phonemes: str) -> int:
    return min(max(len(phonemes), 1), MAX_PACK) - 1


def _ids(phonemes: str, vocab: dict[str, int]) -> list[int]:
    ids, kept = encode(phonemes, vocab)
    if len(kept) > MAX_PHONEMES:  # chunk_phonemized keeps pieces within this; anything else is a bug upstream
        raise ValueError(f"{len(kept)} phonemes is more than Kokoro's {MAX_PHONEMES}; split the text first.")
    return ids


def _setup_error(what: str) -> VoiceSetupError:
    return VoiceSetupError(f"The on-device voice cannot start: {what} is missing from this install. Please reinstall "
                           "the app.")


class TorchBackend:
    """Kokoro through the vendored KModel. `model_dir` holds config.json, kokoro-v1_0.pth and voices/<name>.pt."""

    def __init__(self, model_dir: str | Path, threads: int | None = None):
        # transformers / huggingface_hub are imported by the model code; never let them reach the network
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
        try:
            import torch

            from ._kokoro.model import KModel
        except ImportError as exc:
            raise _setup_error("PyTorch (the 'voice-torch' extra)") from exc

        self._torch = torch
        self.dir = Path(model_dir)
        if threads:
            torch.set_num_threads(threads)
        self.model = KModel(self.dir / CONFIG_FILE, str(self.dir / MODEL_FILE)).eval()
        self.vocab = self.model.vocab
        self._packs: dict[str, object] = {}
        self._lock = threading.Lock()

    def _pack(self, voice: str):
        with self._lock:
            if voice not in self._packs:
                path = self.dir / "voices" / f"{voice}.pt"
                if not path.is_file():
                    raise FileNotFoundError(f"Voice file missing: {path}. Reinstall the app.")
                self._packs[voice] = self._torch.load(path, map_location="cpu", weights_only=True)
            return self._packs[voice]

    def synthesize(self, phonemes: str, voice: str, speed: float) -> Synth:
        torch = self._torch
        ids = _ids(phonemes, self.vocab)
        ref = self._pack(voice)[_pack_index(phonemes)]
        with torch.no_grad():
            audio, dur = self.model.forward_with_tokens(torch.LongTensor([ids]), ref, speed)
        return Synth(audio.squeeze().cpu().numpy().astype(np.float32), dur.cpu().numpy().astype(np.int64))


class OnnxBackend:
    """Kokoro exported to ONNX (fp32 or int8). `voices` is an .npz of name -> (510, 1, 256) style packs.

    Inputs `tokens`, `style`, `speed`; outputs `audio` and, in our own export, `durations` (frames per input id).
    """

    def __init__(self, model: str | Path, voices: str | Path, config: str | Path, threads: int | None = None):
        # Official onnxruntime builds contain Microsoft's 1DS telemetry uploader, on by default (onnxruntime's
        # Privacy.md). The variable must be set before the runtime initialises; the API call stops the rest.
        os.environ["ORT_DISABLE_TELEMETRY"] = "1"
        try:
            import onnxruntime as ort
        except ImportError as exc:
            raise _setup_error("ONNX Runtime (the 'voice' extra)") from exc
        if hasattr(ort, "disable_telemetry_events"):
            ort.disable_telemetry_events()
        opts = ort.SessionOptions()
        if threads:
            opts.intra_op_num_threads = threads
        self.session = ort.InferenceSession(str(model), opts, providers=["CPUExecutionProvider"])
        self._outputs = [o.name for o in self.session.get_outputs()]
        self.vocab = json.loads(Path(config).read_text(encoding="utf-8"))["vocab"]
        with np.load(str(voices), allow_pickle=False) as packs:
            self._names = set(packs.files)
        self._voices_path = str(voices)
        self._packs: dict[str, np.ndarray] = {}
        self._lock = threading.Lock()

    def _pack(self, voice: str) -> np.ndarray:
        with self._lock:  # read each voice once (0.5 MB), not on every sentence; NpzFile is not thread-safe
            if voice not in self._packs:
                if voice not in self._names:
                    raise FileNotFoundError(f"Voice '{voice}' is not in the voice file. Reinstall the app.")
                with np.load(self._voices_path, allow_pickle=False) as packs:
                    self._packs[voice] = np.asarray(packs[voice], dtype=np.float32)
            return self._packs[voice]

    def synthesize(self, phonemes: str, voice: str, speed: float) -> Synth:
        pack = self._pack(voice)
        feed = {
            "tokens": np.array([_ids(phonemes, self.vocab)], dtype=np.int64),
            "style": pack[_pack_index(phonemes)],
            "speed": np.array([speed], dtype=np.float32),
        }
        result = self.session.run(self._outputs, feed)
        audio = np.asarray(result[0], dtype=np.float32).reshape(-1)
        durations = None
        if "durations" in self._outputs:
            durations = np.asarray(result[self._outputs.index("durations")], dtype=np.int64).reshape(-1)
        return Synth(audio, durations)


# ---- word timings --------------------------------------------------------------------------------------------


def group_words(tokens) -> list[list[int]]:
    """Indices of the tokens that make one spoken word; punctuation joins the word before it."""
    groups: list[list[int]] = []
    start_new = True
    for i, tk in enumerate(tokens):
        if start_new or not groups:
            groups.append([])
        groups[-1].append(i)
        start_new = bool(tk.whitespace)
    return groups


def _word_text(tokens, group: list[int]) -> str:
    return "".join(tokens[i].text + (tokens[i].whitespace if i != group[-1] else "") for i in group)


def _spans(tokens) -> list[tuple[int, int]]:
    """(start, end) character offsets of each token inside the phoneme string built by Phonemizer."""
    return token_spans(tokens)


def word_timings(
    tokens, phonemes: str, vocab: dict[str, int], synth: Synth, offset: float = 0.0
) -> tuple[WordTiming, ...]:
    """Per-word start/end seconds for one synthesized piece, shifted by `offset` seconds.

    With Kokoro's duration predictions the times are read off the phoneme durations. Without them the piece's
    measured audio length is shared out by phoneme count.
    """
    audio_s = len(synth.audio) / SAMPLE_RATE
    groups = group_words(tokens)
    spans = _spans(tokens)
    if synth.durations is not None and len(synth.durations) >= 3:
        bounds = _char_bounds(phonemes, vocab, synth.durations)
        lead = max(0, int(synth.durations[0]) - 3) / FRAMES_PER_SECOND  # Kokoro trims 3 frames of the start pad
    else:
        bounds = np.linspace(0.0, audio_s, max(len(phonemes), 1) + 1)
        lead = 0.0
    out = []
    for g in groups:
        a, b = spans[g[0]][0], spans[g[-1]][1]
        start = min(bounds[min(a, len(bounds) - 1)] + lead, audio_s)
        end = min(bounds[min(max(b, a), len(bounds) - 1)] + lead, audio_s)
        out.append(
            WordTiming(
                _word_text(tokens, g),
                round(float(offset + start), 3),
                round(float(offset + max(end, start)), 3),
            )
        )
    return tuple(out)


def _char_bounds(phonemes: str, vocab: dict[str, int], durations: np.ndarray) -> np.ndarray:
    """Seconds at the start of each phoneme character (index i) and at the end of the string (last item)."""
    per_char, j = [], 1  # durations[0] is the start marker
    for c in phonemes:
        if c in vocab and j < len(durations) - 1:
            per_char.append(int(durations[j]))
            j += 1
        else:
            per_char.append(0)
    return np.concatenate([[0], np.cumsum(per_char)]) / FRAMES_PER_SECOND


def estimate_rest(tokens, phonemes: str, seconds_per_phoneme: float, offset: float) -> tuple[WordTiming, ...]:
    """Timings for words that have not been synthesized yet: phoneme count times the speaker's measured rate."""
    spans = _spans(tokens)
    out = []
    for g in group_words(tokens):
        a, b = spans[g[0]][0], spans[g[-1]][1]
        text = "".join(tokens[i].text + (tokens[i].whitespace if i != g[-1] else "") for i in g)
        out.append(
            WordTiming(text, round(offset + a * seconds_per_phoneme, 3), round(offset + b * seconds_per_phoneme, 3))
        )
    return tuple(out)

import importlib.util
import json
import logging
import os
import sys
import types
from itertools import pairwise
from pathlib import Path

import numpy as np
import pytest

from mock_interview import local_backends as lb
from mock_interview import voice_local
from mock_interview.local_g2p import Phonemizer, VoiceSetupError
from mock_interview.voice import PERSONAS, get_persona
from mock_interview.voice_local import LOCAL_VOICES, LocalVoice, local_voice_id, open_backend, pcm16, speed_for
from tests._voice_fakes import FakeBackend, FakeG2P

MAYA = get_persona("maya")


def make_voice(**kw):
    be = kw.pop("backend", None) or FakeBackend()
    return LocalVoice(backend=be, phonemizer=Phonemizer(FakeG2P()), **kw), be


def test_four_personas_map_to_distinct_kokoro_voices():
    assert set(LOCAL_VOICES) == set(PERSONAS)
    assert len(set(LOCAL_VOICES.values())) == 4
    assert all(v[:2] in ("af", "am", "bf", "bm") for v in LOCAL_VOICES.values())
    with pytest.raises(KeyError, match="No on-device voice"):
        local_voice_id(type("P", (), {"id": "nobody"})())


def test_speed_follows_pace_within_a_natural_range():
    assert speed_for(MAYA) == 1.0
    assert speed_for(get_persona("marcus")) == pytest.approx(0.9)
    assert 0.85 <= speed_for(type("P", (), {"pace_wpm": 400})()) <= 1.15


def test_pcm16_clips_and_is_little_endian_16_bit():
    data = pcm16(np.array([0.0, 1.0, -1.0, 2.0, -2.0], dtype=np.float32))
    assert np.frombuffer(data, "<i2").tolist() == [0, 32767, -32767, 32767, -32767]


def test_streams_audio_by_sentence_and_ends_with_the_measured_duration():
    voice, be = make_voice(chunk_bytes=1000)
    chunks = list(voice.synthesize_stream("Hello world. Tell me about a team. You led a team.", MAYA))
    assert len(be.calls) == 3                       # one synthesis per sentence
    assert all(c[1] == "af_heart" and c[2] == 1.0 for c in be.calls)
    audio = [c for c in chunks if c.audio]
    assert all(len(c.audio) <= 1000 for c in audio)
    assert chunks[-1].final and not chunks[-1].audio
    assert chunks[-1].duration_s == pytest.approx(sum(len(c.audio) for c in audio) / 2 / lb.SAMPLE_RATE, abs=1e-3)
    assert all(c.ai_generated for c in chunks)


def test_first_chunk_carries_timings_for_the_whole_line_and_later_sentences_repeat_exact_ones():
    voice, _ = make_voice()
    chunks = list(voice.synthesize_stream("Hello world. Tell me about a team.", MAYA))
    first = chunks[0].words
    assert [w.word for w in first] == ["Hello", "world.", "Tell", "me", "about", "a", "team."]
    assert first[0].start == 0.0 or first[0].start >= 0
    assert all(a.end <= b.start + 1e-6 for a, b in pairwise(first))
    with_words = [c for c in chunks if c.words]
    assert len(with_words) == 2                      # first chunk, and the first chunk of sentence two
    exact = with_words[1].words
    assert [w.word for w in exact] == ["Tell", "me", "about", "a", "team."]
    assert exact[0].start >= chunks[0].words[1].end - 1e-6   # offset by the first sentence's real length
    assert chunks[0].words[-1].end > 0


def test_exact_timings_come_from_the_models_duration_predictions():
    voice, _ = make_voice()
    words = next(iter(voice.synthesize_stream("Hello world.", MAYA))).words
    # FakeBackend: one frame (25 ms) per phoneme character, lead of max(0, 3-3)=0
    hello = len("həlˈO") / lb.FRAMES_PER_SECOND
    assert words[0].start == pytest.approx(0.0, abs=1e-3) and words[0].end == pytest.approx(hello, abs=1e-3)
    assert words[1].start == pytest.approx(hello + 1 / lb.FRAMES_PER_SECOND, abs=1e-3)   # one space frame between


def test_without_durations_timings_are_spread_over_the_measured_audio():
    voice, _ = make_voice(backend=FakeBackend(with_durations=False))
    chunks = list(voice.synthesize_stream("Hello world.", MAYA))
    words = chunks[0].words
    total = chunks[-1].duration_s
    assert words[0].start == 0 and words[-1].end == pytest.approx(total, abs=0.01)
    assert words[0].end < words[1].start + 1e-6 < words[-1].end


def test_empty_text_gives_just_a_final_chunk():
    voice, be = make_voice()
    chunks = list(voice.synthesize_stream("   ", MAYA))
    assert len(chunks) == 1 and chunks[0].final and chunks[0].duration_s == 0 and not be.calls


def test_skipped_words_are_remembered_and_logged(caplog):
    voice, _ = make_voice()
    with caplog.at_level(logging.WARNING):
        list(voice.synthesize_stream("Hello zorblax.", MAYA))
    assert voice.unvoiced == {"zorblax"} and "zorblax" in caplog.text


def test_a_skipped_word_does_not_shift_the_timings_of_the_words_after_it():
    def timings(text):
        voice, _ = make_voice()
        return [(w.word, w.start, w.end) for w in next(iter(voice.synthesize_stream(text, MAYA))).words]

    clean = timings("hello world.")
    skipped = timings("zorblax hello world.")
    assert skipped[0][0] == "zorblax" and skipped[0][1] == skipped[0][2]      # said as nothing, takes no time
    assert skipped[1:] == clean


def test_long_sentences_are_cut_so_the_model_context_is_never_exceeded():
    voice, be = make_voice()
    text = ", ".join(["hello world"] * 120) + "."
    list(voice.synthesize_stream(text, MAYA))
    assert len(be.calls) > 1 and all(len(c[0]) <= 510 for c in be.calls)


def test_needs_a_backend_or_model_folder():
    with pytest.raises(ValueError):
        LocalVoice()


# ---- backends ---------------------------------------------------------------------------------------------

def test_encode_adds_markers_and_drops_symbols_the_model_does_not_know():
    ids, kept = lb.encode("ab?c", {"a": 5, "b": 6, "c": 7})
    assert ids == [0, 5, 6, 7, 0] and kept == "abc"


def test_open_backend_prefers_onnx_and_explains_a_missing_model(tmp_path, monkeypatch):
    with pytest.raises(FileNotFoundError, match="reinstall"):
        open_backend(tmp_path)
    made = []
    monkeypatch.setattr(voice_local, "TorchBackend", lambda d, t: made.append(("torch", d, t)) or "T")
    monkeypatch.setattr(voice_local, "OnnxBackend", lambda m, v, c, t: made.append(("onnx", m.name, v.name, t)) or "O")
    (tmp_path / "kokoro-v1_0.pth").write_bytes(b"x")
    assert open_backend(tmp_path, 2) == "T" and made[-1] == ("torch", tmp_path, 2)     # dev path: torch only
    for name in ("kokoro-v1.0.onnx", "kokoro-v1.0.int8.onnx", "voices-v1.0.bin", "config.json"):
        (tmp_path / name).write_bytes(b"x")
    # the shipping build is ONNX: with both present, ONNX wins unless torch is asked for
    assert open_backend(tmp_path) == "O" and made[-1] == ("onnx", "kokoro-v1.0.int8.onnx", "voices-v1.0.bin", None)
    assert open_backend(tmp_path, prefer="torch") == "T"


def _fake_ort(monkeypatch, outputs=("audio",), result=None, seen=None):
    seen = {} if seen is None else seen

    class Session:
        def __init__(self, path, opts, providers):
            seen["init"] = (path, opts.intra_op_num_threads, providers)
            seen["telemetry_env_at_init"] = os.environ.get("ORT_DISABLE_TELEMETRY")

        def get_outputs(self):
            return [types.SimpleNamespace(name=n) for n in outputs]

        def run(self, names, feed):
            seen["feed"], seen["names"] = feed, names
            return result if result is not None else [np.zeros((1, 2400), dtype=np.float32)]

    def disable():
        seen["disabled"] = True

    fake = types.SimpleNamespace(InferenceSession=Session, disable_telemetry_events=disable,
                                 SessionOptions=lambda: types.SimpleNamespace(intra_op_num_threads=0))
    monkeypatch.setitem(sys.modules, "onnxruntime", fake)
    return seen


def _onnx_files(tmp_path):
    (tmp_path / "config.json").write_text(json.dumps({"vocab": {"a": 4, "b": 9}}), encoding="utf-8")
    np.savez(tmp_path / "voices.npz", af_heart=np.arange(510 * 256, dtype=np.float32).reshape(510, 1, 256))
    return tmp_path / "m.onnx", tmp_path / "voices.npz", tmp_path / "config.json"


def test_onnx_runtime_telemetry_is_switched_off_before_it_starts(tmp_path, monkeypatch):
    # official onnxruntime builds ship Microsoft's 1DS telemetry uploader, on by default; we promise no network
    monkeypatch.delenv("ORT_DISABLE_TELEMETRY", raising=False)
    seen = _fake_ort(monkeypatch)
    lb.OnnxBackend(*_onnx_files(tmp_path))
    assert seen["telemetry_env_at_init"] == "1" and seen["disabled"]


def test_onnx_backend_reads_durations_when_our_export_provides_them(tmp_path, monkeypatch):
    dur = np.array([3, 2, 2, 1], dtype=np.int64)
    seen = _fake_ort(monkeypatch, ("audio", "durations"), [np.zeros(4800, np.float32), dur])
    out = lb.OnnxBackend(*_onnx_files(tmp_path)).synthesize("ab", "af_heart", 1.0)
    assert out.durations.tolist() == [3, 2, 2, 1] and seen["names"] == ["audio", "durations"]


def test_missing_runtime_gives_a_plain_message(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "onnxruntime", None)
    with pytest.raises(VoiceSetupError, match="reinstall"):
        lb.OnnxBackend(*_onnx_files(tmp_path))
    monkeypatch.setitem(sys.modules, "torch", None)
    with pytest.raises(VoiceSetupError, match="reinstall"):
        lb.TorchBackend(tmp_path)


def test_backends_refuse_input_longer_than_the_model_context(tmp_path, monkeypatch):
    _fake_ort(monkeypatch)
    be = lb.OnnxBackend(*_onnx_files(tmp_path))
    with pytest.raises(ValueError, match="510"):
        be.synthesize("a" * 511, "af_heart", 1.0)


def test_onnx_backend_feeds_tokens_style_and_speed(tmp_path, monkeypatch):
    seen = _fake_ort(monkeypatch)
    be = lb.OnnxBackend(*_onnx_files(tmp_path), threads=2)
    out = be.synthesize("ab", "af_heart", 1.1)
    assert seen["init"][1:] == (2, ["CPUExecutionProvider"])
    assert seen["feed"]["tokens"].tolist() == [[0, 4, 9, 0]] and seen["feed"]["speed"].tolist() == [pytest.approx(1.1)]
    assert seen["feed"]["style"].shape == (1, 256) and seen["feed"]["style"][0, 0] == 256   # pack row len("ab")-1
    assert out.audio.shape == (2400,) and out.durations is None
    with pytest.raises(FileNotFoundError, match="not in the voice file"):
        be.synthesize("ab", "nobody", 1.0)


def _tiny_model_dir(tmp_path):
    """A real KModel with random weights and a one-layer BERT: exercises the vendored code, not the sound."""
    import torch

    from mock_interview._kokoro.model import KModel
    cfg = {
        "istftnet": {"upsample_kernel_sizes": [20, 12], "upsample_rates": [10, 6], "gen_istft_hop_size": 5,
                     "gen_istft_n_fft": 20, "resblock_dilation_sizes": [[1, 3, 5]] * 3,
                     "resblock_kernel_sizes": [3, 7, 11], "upsample_initial_channel": 512},
        "dim_in": 64, "dropout": 0.0, "hidden_dim": 512, "max_conv_dim": 512, "max_dur": 2, "multispeaker": True,
        "n_layer": 3, "n_mels": 80, "n_token": 178, "style_dim": 128, "text_encoder_kernel_size": 5,
        "plbert": {"hidden_size": 32, "num_attention_heads": 2, "intermediate_size": 64, "max_position_embeddings": 512,
                   "num_hidden_layers": 1, "dropout": 0.0},
        "vocab": {c: i + 1 for i, c in enumerate("abcdefghi ")},
    }
    (tmp_path / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    real_load = torch.load
    torch.load = lambda *a, **k: {}
    try:
        model = KModel(cfg, "unused")
    finally:
        torch.load = real_load
    names = ("bert", "bert_encoder", "predictor", "text_encoder", "decoder")
    torch.save({n: getattr(model, n).state_dict() for n in names}, tmp_path / lb.MODEL_FILE)
    (tmp_path / "voices").mkdir()
    torch.save(torch.zeros(510, 1, 256), tmp_path / "voices" / "af_heart.pt")
    return tmp_path


@pytest.mark.skipif(importlib.util.find_spec("torch") is None or importlib.util.find_spec("transformers") is None,
                    reason="torch/transformers not installed (voice extra)")
def test_vendored_kmodel_runs_through_the_torch_backend_and_returns_durations(tmp_path):
    be = lb.TorchBackend(_tiny_model_dir(tmp_path), threads=1)
    out = be.synthesize("abc d", "af_heart", 1.0)
    assert out.audio.dtype == np.float32 and out.audio.ndim == 1 and len(out.audio) > 0
    assert len(out.durations) == 7                      # 5 phonemes + start and end markers
    assert len(out.audio) % 600 == 0                    # whole duration frames
    with pytest.raises(FileNotFoundError, match="Voice file missing"):
        be.synthesize("abc", "am_michael", 1.0)
    be.synthesize("abc", "af_heart", 1.0)               # second call uses the cached pack
    assert list(be._packs) == ["af_heart"]


# ---- the one test that makes real speech: skipped unless a real model folder is given ------------------------

MODEL_DIR = os.environ.get("TRUEAI_VOICE_MODEL_DIR")


@pytest.mark.voice_model
@pytest.mark.skipif(not (MODEL_DIR and Path(MODEL_DIR).is_dir()), reason="set TRUEAI_VOICE_MODEL_DIR to run")
def test_real_model_speaks_a_line_with_the_real_g2p():
    voice = LocalVoice(model_dir=MODEL_DIR, threads=2)
    chunks = list(voice.synthesize_stream("Tell me about a time you tuned PostgreSQL. What was the p99?", MAYA))
    pcm = np.frombuffer(b"".join(c.audio for c in chunks), "<i2")
    assert chunks[-1].duration_s > 2 and np.abs(pcm).max() > 1000      # audible, not silence
    assert len(chunks[0].words) == 12 and voice.unvoiced == set()
    assert chunks[0].words[-1].end > chunks[0].words[0].start

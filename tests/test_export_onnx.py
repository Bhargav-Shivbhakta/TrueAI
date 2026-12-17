"""The ONNX export script, run end to end on a tiny random-weight Kokoro (needs torch, onnx and onnxruntime)."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
NEEDS = ("torch", "transformers", "onnx", "onnxruntime")
pytestmark = pytest.mark.skipif(any(importlib.util.find_spec(m) is None for m in NEEDS),
                                reason="needs the voice-torch extra plus onnx (export is a dev tool)")


def _load_tool():
    spec = importlib.util.spec_from_file_location("export_kokoro_onnx", ROOT / "tools" / "export_kokoro_onnx.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_export_matches_the_torch_model_and_gives_durations(tmp_path):
    from mock_interview.local_backends import OnnxBackend
    from tests.test_voice_local import _tiny_model_dir

    (tmp_path / "src").mkdir()
    src = _tiny_model_dir(tmp_path / "src")
    out = tmp_path / "out"
    tool = _load_tool()
    assert tool.main(["--model-dir", str(src), "--out", str(out), "--voices", "af_heart", "--check"]) == 0
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["check"]["durations_equal"] and manifest["check"]["max_abs_diff_fixed_noise"] <= 1e-3
    assert set(manifest["outputs"]) == {
        "kokoro-v1_0.onnx", "voices.npz", "config.json"}
    be = OnnxBackend(out / "kokoro-v1_0.onnx", out / "voices.npz", out / "config.json")
    assert be._outputs == ["audio", "durations"]
    synth = be.synthesize("abc d", "af_heart", 1.0)
    assert synth.durations is not None and len(synth.durations) == 7 and len(synth.audio) > 0
    assert sys.modules.get("phonemizer") is None

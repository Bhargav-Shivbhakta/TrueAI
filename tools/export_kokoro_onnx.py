"""Export Kokoro-82M to ONNX ourselves, from hexgrad's Apache-2.0 weights, for the shipping (no-PyTorch) build.

Why: the ONNX files used for the first measurements came from a third party's GitHub release. We should ship
binaries we built from the original weights, reproducibly, and our export adds a `durations` output so the
ONNX build gets exact word timings for lip sync (the public exports give audio only).

Run on a dev machine with the `voice-torch` extra plus `pip install onnx onnxscript`:

    python tools/export_kokoro_onnx.py --model-dir path/to/Kokoro-82M --out build/voice [--int8] [--check]

`--model-dir` is a local copy of https://huggingface.co/hexgrad/Kokoro-82M (config.json, kokoro-v1_0.pth,
voices/<name>.pt); nothing is downloaded. Writes into `--out`:

    kokoro-v1_0.onnx         inputs tokens [1, n] int64, style [1, 256] float32, speed [1] float32
                             outputs audio [samples] float32 (24 kHz), durations [n] int64 (frames of 600 samples)
    kokoro-v1_0.int8.onnx    with --int8: dynamic int8 quantisation of the same graph
    voices.npz               name -> (510, 1, 256) float32 style packs, for the voices asked for
    config.json              copied unchanged (the vocab)
    manifest.json            sha256 of every input and output file, tool versions, the exact command

`--check` proves the export is faithful. Kokoro's decoder adds random phase and noise (torch.rand / randn_like in
istftnet.py), so two runs of the same model never match sample for sample. The check therefore exports a twin
graph with that noise fixed to a pseudo-random sequence, runs it and the PyTorch model with the same noise, and
fails unless the durations are identical and the audio agrees to 1e-3; it also checks the shipped graph's
durations. Same inputs and same tool versions give byte-identical files.
"""

import argparse
import contextlib
import hashlib
import json
import platform
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DEFAULT_VOICES = ("af_heart", "am_michael", "af_bella", "am_fenrir")  # mock_interview.voice_local.LOCAL_VOICES
CHECK_PHONEMES = "tˈɛl mˌi əbˈWt ɐ tˈIm jˌu lˈɛd ɐ tˈim."
OPSET = 17


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def load_model(model_dir: Path):
    import torch

    from mock_interview._kokoro.model import KModel

    model = KModel(model_dir / "config.json", str(model_dir / "kokoro-v1_0.pth"), disable_complex=True).eval()

    class Export(torch.nn.Module):
        """tokens, style, speed -> audio, durations (KModel.forward_with_tokens, unchanged)."""

        def __init__(self, kmodel):
            super().__init__()
            self.kmodel = kmodel

        def forward(self, tokens, style, speed):
            audio, durations = self.kmodel.forward_with_tokens(tokens, style, speed)
            return audio, durations

    return model, Export(model).eval()


def export_onnx(wrapper, vocab: dict, out: Path) -> Path:
    import torch

    ids = [0, *(vocab[c] for c in CHECK_PHONEMES if c in vocab), 0]
    args = (torch.LongTensor([ids]), torch.zeros(1, 256), torch.ones(1))
    path = out if out.suffix == ".onnx" else out / "kokoro-v1_0.onnx"
    if out.name == "check-fixed-noise":
        path = out.with_suffix(".onnx")
    torch.onnx.export(
        wrapper, args, str(path), input_names=["tokens", "style", "speed"], output_names=["audio", "durations"],
        dynamic_axes={"tokens": {1: "n"}, "audio": {0: "samples"}, "durations": {0: "n"}},
        opset_version=OPSET, do_constant_folding=True, dynamo=False,
    )
    return path


def quantize_int8(src: Path) -> Path:
    from onnxruntime.quantization import QuantType, quantize_dynamic

    dst = src.with_name("kokoro-v1_0.int8.onnx")
    quantize_dynamic(str(src), str(dst), weight_type=QuantType.QInt8)
    return dst


def export_voices(model_dir: Path, names, out: Path) -> Path:
    import numpy as np
    import torch

    packs = {}
    for name in names:
        pt = model_dir / "voices" / f"{name}.pt"
        if not pt.is_file():
            raise SystemExit(f"voice file missing: {pt}")
        packs[name] = torch.load(pt, map_location="cpu", weights_only=True).numpy().astype(np.float32)
        if packs[name].shape != (510, 1, 256):
            raise SystemExit(f"{pt}: unexpected shape {packs[name].shape}")
    path = out / "voices.npz"
    np.savez(path, **packs)
    return path


@contextlib.contextmanager
def fixed_noise():
    """Make the decoder's random phase and noise a fixed pseudo-random sequence (only for --check).

    Zero noise is no good: a pure sine leaves STFT bins whose imaginary part is exactly +0 or -0, where atan2
    flips by 2 pi between implementations. The sequence is an integer hash of the element index, built from
    traceable int64 ops, so PyTorch and the traced ONNX graph compute exactly the same values.
    """
    import torch

    saved = torch.rand, torch.randn_like
    calls = [0]

    def uniform(shape, dtype=torch.float32):
        n = 1
        for d in shape:
            n *= int(d)
        calls[0] += 1
        i = torch.arange(n, dtype=torch.int64) + calls[0] * 7919
        h = (i * 1103515245 + 12345) % 2147483648
        h = (h * 1103515245 + 12345) % 2147483648
        return (h.to(dtype) / 2147483648.0).reshape(tuple(int(d) for d in shape))

    def rand(*size, **kw):
        shape = size[0] if len(size) == 1 and isinstance(size[0], (tuple, list, torch.Size)) else size
        return uniform(shape, kw.get("dtype") or torch.float32)

    def randn_like(t, **kw):
        return (uniform(t.shape, t.dtype) - 0.5) * 3.4641016  # unit variance; the shape of the noise is irrelevant

    torch.rand, torch.randn_like = rand, randn_like
    try:
        yield
    finally:
        torch.rand, torch.randn_like = saved


def check(model, wrapper, onnx_path: Path, voices_path: Path, vocab: dict, voice: str) -> dict:
    import numpy as np
    import onnxruntime as ort
    import torch

    from mock_interview.local_backends import OnnxBackend

    ref = torch.from_numpy(np.load(voices_path)[voice][len(CHECK_PHONEMES) - 1])
    ids = [0, *(vocab[c] for c in CHECK_PHONEMES if c in vocab), 0]
    feed = {"tokens": np.array([ids], dtype=np.int64), "style": ref.numpy(), "speed": np.ones(1, np.float32)}
    with fixed_noise(), torch.no_grad():
        audio_t, dur_t = model.forward_with_tokens(torch.LongTensor([ids]), ref, 1.0)
    with fixed_noise():  # tracing runs the model once more and bakes the same noise into the twin graph
        twin = export_onnx(wrapper, vocab, onnx_path.parent / "check-fixed-noise")
    try:
        audio_o, dur_o = ort.InferenceSession(str(twin), providers=["CPUExecutionProvider"]).run(None, feed)
    finally:
        twin.unlink()
    shipped = OnnxBackend(onnx_path, voices_path, onnx_path.parent / "config.json").synthesize(CHECK_PHONEMES, voice,
                                                                                               1.0)
    a, b = audio_t.numpy().reshape(-1), np.asarray(audio_o).reshape(-1)
    report = {
        "durations_equal": bool(np.array_equal(dur_t.numpy().reshape(-1), np.asarray(dur_o).reshape(-1))),
        "shipped_durations_equal": bool(np.array_equal(dur_t.numpy().reshape(-1), shipped.durations)),
        "samples": [len(a), len(b), len(shipped.audio)],
        "max_abs_diff_fixed_noise": float(np.max(np.abs(a - b))) if len(a) == len(b) else None,
    }
    diff = report["max_abs_diff_fixed_noise"]
    if not (report["durations_equal"] and report["shipped_durations_equal"]) or diff is None or diff > 1e-3:
        raise SystemExit(f"ONNX export does not match the PyTorch model: {report}")
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--voices", nargs="+", default=list(DEFAULT_VOICES))
    ap.add_argument("--int8", action="store_true", help="also write a dynamically quantised int8 model")
    ap.add_argument("--check", action="store_true", help="compare the export with the PyTorch model")
    args = ap.parse_args(argv)

    import onnx
    import torch

    torch.manual_seed(0)
    args.out.mkdir(parents=True, exist_ok=True)
    vocab = json.loads((args.model_dir / "config.json").read_text(encoding="utf-8"))["vocab"]
    shutil.copyfile(args.model_dir / "config.json", args.out / "config.json")
    model, wrapper = load_model(args.model_dir)
    outputs = [export_onnx(wrapper, vocab, args.out)]
    onnx.checker.check_model(str(outputs[0]))
    if args.int8:
        outputs.append(quantize_int8(outputs[0]))
    outputs.append(export_voices(args.model_dir, args.voices, args.out))
    report = check(model, wrapper, outputs[0], outputs[-1], vocab, args.voices[0]) if args.check else None

    inputs = [args.model_dir / "config.json", args.model_dir / "kokoro-v1_0.pth",
              *(args.model_dir / "voices" / f"{v}.pt" for v in args.voices)]
    manifest = {
        "source": "hexgrad/Kokoro-82M (Apache-2.0), exported by TrueAI with tools/export_kokoro_onnx.py",
        "command": [Path(sys.argv[0]).name, *(argv if argv is not None else sys.argv[1:])],
        "versions": {"python": platform.python_version(), "torch": torch.__version__, "onnx": onnx.__version__,
                     "opset": OPSET},
        "inputs": {p.name if p.parent == args.model_dir else f"voices/{p.name}": sha256(p) for p in inputs},
        "outputs": {p.name: sha256(p) for p in [*outputs, args.out / "config.json"]},
        "check": report,
    }
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                                            encoding="utf-8")
    print(f"wrote {', '.join(p.name for p in outputs)} and manifest.json to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

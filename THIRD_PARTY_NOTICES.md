# Third-party notices

TrueAI includes the open-source components below. Show this file in the app (About, then Licenses) and put it in
the installer. The full licence texts are in `third_party_licenses/` and inside each package's own
`*.dist-info/licenses` folder, which the installer must keep.

This file covers the on-device interviewer voice in its shipping form: the `voice` extra (ONNX Runtime, no
PyTorch). The avatar and lip-sync components (section 6) are listed so the notice is ready when they are bundled;
they are not in this build yet. Before each release, regenerate the component list from the frozen bundle (for
example with `pip-licenses --with-license-file --with-notice-file` in the build environment) and compare it with
this file: anything new needs a line here.

Status: written from the licence review dated 17 Dec 2026 (`license-report.md`) and from the installed wheels'
metadata. It is a compliance reading, not legal advice; get a lawyer's sign-off before launch.

## 1. Voice model: Kokoro-82M (Apache-2.0)

The interviewer's voice uses Kokoro-82M by hexgrad (https://huggingface.co/hexgrad/Kokoro-82M): the model weights and
the voice packs (`af_heart`, `am_michael`, `af_bella`, `am_fenrir`) are licensed under the Apache License 2.0. TrueAI
is not made by, and is not endorsed by, the Kokoro authors; "Kokoro" is not a TrueAI product name (Apache-2.0 section 6
grants no trademark rights).

**Modified files (Apache-2.0 section 4(b)).** `mock_interview/_kokoro/` contains the neural-network code of `kokoro`
0.9.4 (Copyright hexgrad and the Kokoro contributors, https://github.com/hexgrad/kokoro), modified by TrueAI:

| File | What TrueAI changed |
| --- | --- |
| `model.py` | Loads config and weights from local files only (no Hugging Face download); standard `logging` instead of `loguru`; removed the unused ONNX wrapper class. |
| `istftnet.py` | `CustomSTFT` import made relative. |
| `custom_stft.py` | Removed an unused import. |
| `modules.py` | Header notice only. |

The upstream `pipeline.py` and `__init__.py` are **not** used: they import `misaki.espeak`, which loads GPL-3
`phonemizer` and `libespeak-ng` into the process. TrueAI calls the model directly and phonemizes with misaki's
English G2P without espeak (`mock_interview/local_g2p.py`). The licence text is in
`mock_interview/_kokoro/LICENSE-kokoro-Apache-2.0.txt`.

## 2. Apache License 2.0

Full text: `third_party_licenses/Apache-2.0.txt`. None of these projects ships a NOTICE file that must be repeated.

| Component | Version | Copyright holder |
| --- | --- | --- |
| kokoro (vendored, see section 1) | 0.9.4 | hexgrad and contributors |
| Kokoro-82M weights and voice packs (shipped as TrueAI's own ONNX export, `tools/export_kokoro_onnx.py`, a format conversion of the Apache-2.0 weights) | v1.0 | hexgrad |
| misaki (English G2P and dictionaries) | 0.9.4 | hexgrad and contributors |
| regex | 2026.x | Matthew Barnett (Apache-2.0 AND CNRI-Python) |
| flatbuffers (dependency of ONNX Runtime) | 26.x | Google Inc. |
| packaging (dependency of ONNX Runtime; Apache-2.0 OR BSD-2-Clause) | 26.x | Donald Stufft and contributors |

Development only, not in the installer: transformers, huggingface_hub, safetensors, tokenizers (Apache-2.0) and
PyTorch, used by the `voice-torch` extra and the ONNX export tool.

## 3. MIT and BSD licences

Full MIT text: `third_party_licenses/MIT.txt`. The copyright holders for the MIT-licensed components are:

| Component | Copyright |
| --- | --- |
| spaCy | 2016-2024 ExplosionAI GmbH, 2016 spaCy GmbH, 2015 Matthew Honnibal |
| en_core_web_sm 3.8.0 (spaCy English model; trained on OntoNotes 5 and WordNet 3.0, which Explosion licenses for this use) | 2021 ExplosionAI GmbH |
| thinc, srsly, cymem, preshed, murmurhash, catalogue, confection, wasabi, weasel, spacy-legacy, spacy-loggers | ExplosionAI GmbH, Matthew Honnibal, Ines Montani |
| addict | 2014 Mats Julian Olsen |
| ONNX Runtime (runs the voice model) | Microsoft Corporation. Its wheel carries `onnxruntime/ThirdPartyNotices.txt` (Eigen under MPL-2.0, protobuf, abseil, re2, and others): the installer must keep that file next to the library and show it with these notices. Microsoft's source offer for those components is at the top of that file. |
| pydantic, typer, smart_open, cloudpathlib, and other small dependencies of spaCy | their authors, see each package's `dist-info/licenses` |

BSD-style licences (the licence text and copyright line in each wheel must stay with it): NumPy (Copyright
2005-2025 NumPy Developers), protobuf (Google, BSD-3-Clause, dependency of ONNX Runtime), blis, jinja2, MarkupSafe.

**NumPy's bundled libraries.** NumPy wheels carry OpenBLAS and LAPACK (BSD-3-Clause) and, on Linux, the GCC runtime
library libgfortran inside `numpy.libs/libscipy_openblas*.so`, licensed GPL-3.0-or-later **with the GCC Runtime
Library Exception 3.1**. The exception allows distributing it with closed-source programs; keep NumPy's
`LICENSE.txt` (it lists every bundled library) in the installer.

**Do not ship** PyTorch or the NVIDIA CUDA wheels that PyPI's Linux `torch` pulls in (`nvidia-*`, `cuda-*`; licence
"NVIDIA Proprietary Software"). The installer is built from the `voice` extra (ONNX, no PyTorch);
`python tools/check_no_gpl.py --shipping --bundle <unpacked installer>` fails if any NVIDIA library is present.

**ONNX Runtime telemetry.** Official ONNX Runtime builds contain Microsoft's telemetry uploader, on by default. TrueAI
switches it off (`ORT_DISABLE_TELEMETRY=1` before the runtime starts, then `disable_telemetry_events()`), so the
voice sends nothing to Microsoft.

**Sign-in storage.** `keyring` (MIT, Copyright Jason R. Coombs and contributors) keeps the sign-in token in the
operating system's credential store. Its dependencies are MIT (jaraco.classes, jaraco.functools, jaraco.context,
more-itertools, jeepney), BSD-3-Clause (SecretStorage on Linux, pywin32-ctypes on Windows) and, on Python 3.11 and
older, Apache-2.0 (importlib_metadata). When the engine is frozen, include `keyring.backends.Windows` and
`keyring.backends.macOS` as hidden imports.

**MPL-2.0 (file-level copyleft, used unmodified):** certifi and tqdm. Keep their licence files; do not change them.

## 4. LGPL-2.1: num2words

num2words 0.5.14 (Copyright (c) 2003 Taro Ogawa and 2013 Savoir-faire Linux inc.; https://github.com/savoirfairelinux/num2words)
turns numbers into words ("300" to "three hundred") for the voice. It is licensed under the GNU Lesser General
Public License 2.1: `third_party_licenses/LGPL-2.1-num2words.txt`.

TrueAI uses it **unmodified and replaceable**: it is imported as an ordinary Python package from `site-packages`,
and the installer must keep it as a separate, visible folder (never frozen into one opaque binary). You may
replace it with another version of the library, and nothing in TrueAI's licence terms forbids reverse engineering
done to make such a replacement work.

## 5. Credits for training data (Creative Commons Attribution)

The Kokoro model card asks that the CC BY audio used to train Kokoro v1.0 is credited:

* Koniwa `tnc` corpus, under 1 hour: Creative Commons Attribution 3.0 (CC BY 3.0).
* SIWIS French speech synthesis database, under 11 hours: Creative Commons Attribution 4.0 (CC BY 4.0).

Kokoro was trained on permissively licensed or non-copyrighted audio data, according to its model card.

## 6. Planned: avatar and lip sync (MIT; not in this build)

When the avatar ships, add its notices here and in the installer. From the licence review:

| Component | Copyright |
| --- | --- |
| three.js | 2010-2026 three.js authors |
| TalkingHead | 2023-2024 Mika Suominen |
| HeadAudio | 2025 Mika Suominen |
| @interviewflowai/talking-avatar (MIT) | 2026 InterviewFlowAI |
| Microsoft Rocketbox avatars (MIT) | 2020 Microsoft |

Credit (CC BY 4.0, courtesy): the talking-avatar lip-sync model was trained on LibriTTS-R.

## 7. Excluded on purpose

These must never be in the app or its installer; `python tools/check_no_gpl.py` fails the build if one appears:
`phonemizer`, `phonemizer-fork`, `espeakng-loader` (it bundles GPL-3 `libespeak-ng`), `libespeak-ng` itself,
classic eSpeak (`libespeak`), `piper-phonemize` (bundles libespeak-ng), the `espeakng` / `py-espeak-ng` wrappers,
and `pykakasi` (GPL-3). With `--shipping` / `--bundle` it also fails on NVIDIA's proprietary CUDA libraries.
Install misaki **without** its `[en]` extra and do not install the `kokoro` package.

Not shipped either: third-party ONNX exports of Kokoro (for example the `kokoro-onnx` project's release files,
whose code is MIT but whose model files are someone else's conversion). TrueAI ships its own export, made
reproducibly from hexgrad's weights with `tools/export_kokoro_onnx.py`; `manifest.json` records the hashes.

## 8. AI-generated audio

The interviewer's voice is synthetic. Every audio chunk the app produces is flagged `ai_generated`, files saved by
the app carry a machine-readable AI marking (`mock_interview/audio_mark.py`), and the interviewer says it is an AI in
its first sentence. The file marking is metadata: re-encoding the audio (to MP3, through a screen recorder) removes
it; there is no in-band watermark.

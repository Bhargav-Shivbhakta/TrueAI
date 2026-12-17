# Mock interviews (Phase 3)

`python -m mock_interview run --area software --minutes 15 --fake` runs a scripted session with fakes and prints the debrief
(`--json` for the full record, `--verbose` to watch captions). Live audio needs the desktop app (Phase 4).

| Module | Job |
| --- | --- |
| `plan.py` | Picks about 5 questions per 15 minutes from `eval/data/questions/<slug>.json`, plus up to 2 from the job description and profile (Haiku 5.5). Same seed, same plan. |
| `interviewer.py` | Turn loop: intro (says it is an AI interviewer) -> ask -> listen -> follow-up (at most 2 per question) -> next -> wrap-up. Hard time budget with the closing line reserved; no question is asked without room to answer it. Follow-up decisions time out after 4 s and fall back to rules. If the voice fails, captions carry on. Emits caption, lip-sync, timer and state events. |
| `listener.py` | Ends an answer after 3 s of silence using the live segmenter's pause rule. The answer limit runs from the end of the question. |
| `voice.py` | TTS protocol, Deepgram Aura-2 adapter, fake, 4 personas. Every `SpeechChunk` has `ai_generated=True`. |
| `voice_local.py`, `local_g2p.py`, `local_backends.py`, `tech_lexicon.py` | On-device voice (Kokoro-82M, Apache-2.0): sentence-by-sentence streaming, word timings for lip sync, 4 persona voices. Phonemes come from misaki without espeak-ng (GPL) plus a 350-term tech lexicon; the model runs through the vendored `_kokoro/` code (torch) or an ONNX file. Needs the `voice` extra. `python tools/scan_unvoiced.py` lists words the voice cannot say. |
| `audio_mark.py` | Machine-readable AI marking for saved audio (EU AI Act Art. 50(2)). |
| `analysis.py`, `debrief.py` | Metrics computed in code (fillers, pace, length, STAR, specificity); one Opus 5.5 call, sized to what is left under the cap, for feedback and stronger answers built only from the profile under the live tense rule. |
| `sources.py` | Flags stronger-answer lines the profile does not back: no source, a source not in the profile, or a number the profile lacks. |
| `quota.py`, `pricing.py` | One free 15-minute mock per verified account, claimed atomically; cost meter and cap (default $1.00) with a reserve for the debrief and closing line; all prices, dated, in `pricing.py`. |

Rules: user content stays on the laptop; the backend sees only account, used flag and minutes. Transcripts need
`filler_words=true` on the speech-to-text stream (`DeepgramStream(filler_words=True)`) or filler counts read zero.

Phase 4 must provide: a candidate listener that returns on silence even when no transcript events arrive
(the transcript listener reads an event stream and has no clock of its own), the shared session clock for
`start_s`, reconnects for a dropped speech-to-text stream (as `live/runner.py` does), and a backend whose
free-session claim is one atomic step.

## On-device voice

* Install: `pip install 'copilot-core[voice]'` is the shipping build (ONNX Runtime, no PyTorch). `[voice-torch]` adds
  PyTorch for development and for `tools/export_kokoro_onnx.py`; take PyTorch from the CPU index
  (`https://download.pytorch.org/whl/cpu`) and never ship it: PyPI's Linux torch pulls NVIDIA proprietary wheels.
  misaki 0.9.4 needs Python 3.12 or older. Never install `kokoro` or `misaki[en]`.
* Gates for a release build: `python tools/check_no_gpl.py --shipping --bundle <unpacked installer>` (GPL speech
  code, NVIDIA libraries) and `python tools/scan_unvoiced.py` (0 words the voice cannot say).
* Model folder (inside the app, no downloads): our own export, made with
  `python tools/export_kokoro_onnx.py --model-dir <hexgrad/Kokoro-82M copy> --out <dir> --int8 --check`:
  `kokoro-v1_0.onnx` (and `.int8.onnx`), `voices.npz`, `config.json`, `manifest.json` (sha256 of everything).
  Do not ship third-party ONNX exports. `LocalVoice(model_dir=...)` prefers ONNX; with only `kokoro-v1_0.pth` and
  `voices/<name>.pt` it uses the torch backend.
* Word timings: exact (Kokoro's duration predictions) from our export and from the torch backend; a graph with audio
  only falls back to timings spread over the measured audio.
* No network: spaCy's model is pre-installed (load_g2p never downloads), the torch path sets `HF_HUB_OFFLINE`, and
  `OnnxBackend` switches off ONNX Runtime's built-in Microsoft telemetry (`ORT_DISABLE_TELEMETRY=1`) before it starts.
  The app entry point should also set `ORT_DISABLE_TELEMETRY=1` at start-up, before anything imports onnxruntime.
* Words misaki cannot read, including parts of joined words ("lockout/tagout"), are reported in `LocalVoice.unvoiced`
  and by `tools/scan_unvoiced.py`; add them to `tech_lexicon.py`.
* AI marking: every `SpeechChunk` has `ai_generated=True`; saved WAV files carry RIFF metadata (`audio_mark.py`). This
  is metadata only: re-encoding (MP3, a screen recorder, a phone) removes it. There is no in-band watermark yet.
* Licences and credits: `THIRD_PARTY_NOTICES.md`.

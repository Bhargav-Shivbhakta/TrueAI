# Mock interviews (Phase 3)

`python -m mock run --area software --minutes 15 --fake` runs a scripted session with fakes and prints the debrief
(`--json` for the full record, `--verbose` to watch captions). Live audio needs the desktop app (Phase 4).

| Module | Job |
| --- | --- |
| `plan.py` | Picks about 5 questions per 15 minutes from `eval/data/questions/<slug>.json`, plus up to 2 from the job description and profile (Haiku 5.5). Same seed, same plan. |
| `interviewer.py` | Turn loop: intro (says it is an AI interviewer) -> ask -> listen -> follow-up (at most 2 per question) -> next -> wrap-up. Hard time budget with the closing line reserved. Emits caption, lip-sync, timer and state events. |
| `listener.py` | Ends an answer after 3 s of silence using the live segmenter's pause rule. |
| `voice.py` | TTS protocol, Deepgram Aura-2 adapter, on-device `LocalVoice` stub (Kokoro, pending licence review), fake, 4 personas. |
| `analysis.py`, `debrief.py` | Metrics computed in code; one Opus 5.5 call for feedback and stronger answers built only from the profile under the live tense rule. |
| `quota.py`, `pricing.py` | One free 15-minute mock per verified account; cost meter and cap (default $1.00); all prices in `pricing.py`. |

Rules: user content stays on the laptop; the backend sees only account, used flag and minutes. Transcripts need
`filler_words=true` on the speech-to-text stream (`DeepgramStream(filler_words=True)`) or filler counts read zero.

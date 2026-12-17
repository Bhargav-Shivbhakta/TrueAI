# Mock interviews (Phase 3)

`python -m mock_interview run --area software --minutes 15 --fake` runs a scripted session with fakes and prints the debrief
(`--json` for the full record, `--verbose` to watch captions). Live audio needs the desktop app (Phase 4).

| Module | Job |
| --- | --- |
| `plan.py` | Picks about 5 questions per 15 minutes from `eval/data/questions/<slug>.json`, plus up to 2 from the job description and profile (Haiku 5.5). Same seed, same plan. |
| `interviewer.py` | Turn loop: intro (says it is an AI interviewer) -> ask -> listen -> follow-up (at most 2 per question) -> next -> wrap-up. Hard time budget with the closing line reserved; no question is asked without room to answer it. Follow-up decisions time out after 4 s and fall back to rules. If the voice fails, captions carry on. Emits caption, lip-sync, timer and state events. |
| `listener.py` | Ends an answer after 3 s of silence using the live segmenter's pause rule. The answer limit runs from the end of the question. |
| `voice.py` | TTS protocol, Deepgram Aura-2 adapter, on-device `LocalVoice` stub (Kokoro, pending licence review), fake, 4 personas. |
| `analysis.py`, `debrief.py` | Metrics computed in code (fillers, pace, length, STAR, specificity); one Opus 5.5 call, sized to what is left under the cap, for feedback and stronger answers built only from the profile under the live tense rule. |
| `sources.py` | Flags stronger-answer lines the profile does not back: no source, a source not in the profile, or a number the profile lacks. |
| `quota.py`, `pricing.py` | One free 15-minute mock per verified account, claimed atomically; cost meter and cap (default $1.00) with a reserve for the debrief and closing line; all prices, dated, in `pricing.py`. |

Rules: user content stays on the laptop; the backend sees only account, used flag and minutes. Transcripts need
`filler_words=true` on the speech-to-text stream (`DeepgramStream(filler_words=True)`) or filler counts read zero.

Phase 4 must provide: a candidate listener that returns on silence even when no transcript events arrive
(the transcript listener reads an event stream and has no clock of its own), the shared session clock for
`start_s`, reconnects for a dropped speech-to-text stream (as `live/runner.py` does), and a backend whose
free-session claim is one atomic step.

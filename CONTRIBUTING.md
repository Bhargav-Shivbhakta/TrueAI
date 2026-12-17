# How we build TrueAI

Full architecture: see the "TrueAI - company and system architecture" doc. This file holds the rules that every change must follow. The AI reviewers read this file on every PR.

## Rules for every push

1. Never push to `main`. Branch names: `feat/...`, `fix/...`, `docs/...`, `sec/...`, `chore/...`.
2. One change per pull request. Aim for under ~400 changed lines; split bigger work.
3. Commit messages say what and why: `feat(live): stream answers token by token`.
4. Fill in the PR template.
5. Tests ship with the code. Bug fixes first add a test that reproduces the bug.
6. All gates must be green; the PR then squash-merges itself. Nobody bypasses a red gate.
7. Never weaken a gate in the same PR as a feature. Changes to CI, `tools/compliance_check.py` or security settings go in their own `sec/` or `chore/` PR, approved by hand.
8. Releases are tagged from `main` only.

## Engineering design rules

1. No user content on our servers. Audio, transcripts, resumes and cards stay on the device. The backend stores accounts, payments and hours only.
2. Providers are swappable: all model and speech-to-text calls go through one interface.
3. Grounded or silent: live answers use only facts from the confirmed profile and cards; missing evidence is said out loud, never guessed.
4. Latency budget: under 2 s from the end of a question to the first words on screen.
5. Secrets never in code: environment variables or the OS keychain only.
6. Every feature ships with tests. Coverage must stay at or above 80%.
7. UTF-8 everywhere (`encoding="utf-8"` on every file read/write) and `pathlib` for paths.
8. Small modules with one job each. Over ~400 lines per file or ~50 lines per function is a review flag.

## Product and UX rules

1. Consent first: live mode is locked until the consent checkbox is ticked, every session. Code that starts a live session must call `require_consent()`.
2. The app is visible by design and never hides itself from screen sharing.
3. Talking points, not scripts: 3-6 short points, each naming its source project.
4. Review every screen top to bottom as the user sees it before merge: empty, error and loading states, small windows, dark mode, keyboard use.
5. Plain-language errors that say what happened and what to do next.
6. Hours left and the refund formula are always one click away.

## Which AI model does what

| Role | Model |
| --- | --- |
| Architect, Verifier, Security and Legal reviewers, hard bugs | Claude Opus 5.5 |
| Feature builder (code + tests) | Claude Sonnet 5.5 |
| Routine work (docs, commit messages, PR summaries, lint fixes) | Claude Haiku 5.5 |

Start with the cheapest suitable model; after two failed attempts, move up one level. The model that wrote a change never reviews it.

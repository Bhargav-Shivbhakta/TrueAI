# App bridge: how the desktop app talks to the engine

The desktop app (`app/`, Tauri 2 + TypeScript) shows the screens. The engine (`app_bridge/`, Python) does the work:
profile, live sessions, coding help, mock interviews, past sessions. They run as two processes on the user's computer
and talk over a pipe. User content (resume, projects, transcripts, screenshots) never goes anywhere except to the AI
providers, as before; the backend only sees accounts, billing and usage (`app_bridge/backend_client.py`).

```
 web view (app/src)  <--events/invoke-->  Rust shell (app/src-tauri)  <--stdin/stdout lines-->  python -m app_bridge
```

## Why a stdio sidecar

The engine is a child process of the app. A pipe between a parent and its child is private to the two of them: no
port for another program (or a web page, through the browser) to find, no secret to leak, nothing to configure, and it
shuts down when the app does. A local HTTP or WebSocket server would need a port, a per-launch token and an origin
check. `--dev-ws PORT` exists only so the screens can be built and screenshotted in a normal browser. It binds
127.0.0.1, needs a random token and refuses other origins. The app never starts it and production builds never connect to it.

## Protocol (version 1)

One JSON object per line (UTF-8, `\n`). A line is at most 40 MB (a photo). `stdout` carries the protocol only;
the engine sends its own logs to `stderr`.

| Direction | Shape |
| --- | --- |
| request (app to engine) | `{"id": 7, "method": "live.start", "params": {...}}` |
| notification (no answer) | `{"method": "mock.mic", "params": {"pcm_b64": "..."}}` (same, without `id`) |
| answer | `{"id": 7, "ok": true, "result": {...}}` or `{"id": 7, "ok": false, "error": {"code": "...", "message": "...", "data": {...}}}` |
| event (engine to app) | `{"event": "live.token", "data": {...}}` |

The first line the engine writes is the event `ready`, with the data of `app.hello`:
`protocol`, `version`, `engine` (`real` or `fake`), `demo`, `hotkey`, `consent_statement`, `free_minutes`.
The app refuses to continue if `protocol` is not the number it was built for.

Error `message` is always plain language that can be shown to the user as is. `code` is for the app's logic:
`bad_request`, `invalid_input`, `unknown_method`, `not_found`, `no_profile`, `busy`, `already_running`,
`session_active`, `no_live_session`, `no_pass`, `no_hours`, `signed_out`, `backend_refused`, `no_ai_key`, `audio_unavailable`, `capture_unavailable`,
`capture_failed`, `too_large`, `consent_required`, `quota`, `backend_unavailable`, `internal`.

### Methods

| Area | Methods |
| --- | --- |
| App | `app.hello`, `settings.get`, `settings.set`, `usage.get` (hours and the refund formula), `audio.check`, `home.get` |
| Profile | `profile.get`, `profile.update`, `profile.confirm`, `profile.import_resume`, `projects.list/get/add/update/answer/confirm`, `job.get`, `job.save` |
| Consent | `consent.prepare`, `consent.record` |
| Live | `live.start` (calls `require_consent()`), `live.stop`, `live.pause`, `live.refine`, `live.state` |
| Coding help | `coding.target`, `coding.windows`, `coding.choose`, `coding.request` (`kind`: `capture`, `upload`, `clipboard`, `text`) |
| Mock interview | `mock.options`, `mock.start`, `mock.stop`, `mock.mic` (notification, 100 ms of 16 kHz 16-bit PCM) |
| Past sessions | `sessions.list`, `sessions.get`, `sessions.delete`, `sessions.export` |
| Account | `auth.status`, `auth.request_code`, `auth.verify_code`, `auth.sign_out`, `account.delete`, `privacy.get` |
| Pass | `checkout.terms`, `checkout.start` (returns the Stripe page address; the shell opens it), `checkout.status` (polled), `refund.request` |

### Events

`live.started`, `live.question`, `live.token`, `live.answer`, `live.status`, `live.tick`, `live.ended`;
`coding.begin`, `coding.status`, `coding.token`, `coding.done`, `coding.failed`;
`mock.event` (the interviewer's caption, speaking start/stop with word times, listening, state), `mock.audio`
(24 kHz PCM of the interviewer's voice), `mock.heard`, `mock.status`, `mock.tick`, `mock.finished`, `mock.failed`;
`auth.changed` (signed in or out, also when the server ends the session); `engine.lost` is raised by the app side when the pipe closes.

## Rules the bridge enforces

- **Consent first.** `live.start` fails with `consent_required` unless the user's tick was recorded by
  `consent.record`, and the code path calls `require_consent()` itself (the compliance gate looks for it).
- **Visible by design.** Nothing here, in the shell or in the pages hides the app from capture or sharing.
  `app/tests/shell-config.test.ts` fails if a window-hiding or click-through setting appears.
- **The user's camera and microphone.** The camera preview is a local `<video>`; its pictures are never read,
  saved or sent. The microphone goes to speech-to-text during a mock interview only; neither is recorded.
- **Window title before each capture.** `coding.target` returns the window that would be captured; the app shows it
  and, with the default setting, asks for Enter before `coding.request` with `kind: "capture"` runs.

## Running it

```
python -m app_bridge                         # the real engine, over stdin/stdout
python -m app_bridge --engine fake           # demo mode: scripted interviewer, sample profile, no AI calls
python -m app_bridge --engine fake --dev-ws 8765   # same, plus a localhost WebSocket for browser development
```

Development (from `app/`): `npm install`, then `npm run tauri:dev` (starts Vite, the shell and `python -m app_bridge`;
set `TRUEAI_ENGINE_CMD="python -m app_bridge --engine fake"` for demo mode). Or run the engine with `--dev-ws` and
open `http://127.0.0.1:1420/?engine=<the ws address it prints>` in a browser (development builds only).
`TRUEAI_DEMO_SPEED` (default 4) speeds up the scripted interviewer.

## What is real and what is a stand-in

Real: the protocol, the dispatcher, consent, hours auto-stop, profile/projects/sessions storage, coding help,
mock interviews with the real interviewer logic, debriefs, and the backend client: `app_bridge/backend_client.py`
holds the typed interface, one type per backend response (`Hours`, `PassTerms`, `RefundQuote`, `FreeMockStatus`,
`FreeMockFinish`, `UsageReport`, `SessionCredentials` with `lease_seconds`/`renew_after_seconds`), and
`app_bridge/backend_http.py` implements it over `backend/api/routes.py` (tested against the FastAPI app in process).
Sign-in is real: with `TRUEAI_BACKEND_URL` set (https; loopback http for development) the engine signs in with the
emailed code, keeps the token in the OS credential store through the Python `keyring` package (MIT) and uses
`HttpBackendClient` with it; the token never reaches the screens. Only the operating system's own stores are used
(Windows Credential Locker, macOS Keychain, Secret Service/libsecret, KWallet: `SECURE_BACKENDS` in
`session_store.py`), never keyring's chainer, a file or a plugin; without one the sign-in lasts until the app closes.
The engine never follows a redirect (it would carry the token elsewhere). A release shell starts the engine with
`TRUEAI_BUILD=release` (and a packaged engine counts as release): it then refuses a backend on this computer. Unset, or with `--engine fake`, it runs the fake,
signed in as the sample person (signing out and in works: any email, code 123456; `offline@example.com`,
`limit@example.com` and code `111111` show the error states). A backend error reaches the app as
`backend_refused` with `data.backend_code` (the backend's own code, such as `bad_code` with `tries_left`,
`too_many_codes` with `retry_after_seconds`, `pass_open`, `checkout_pending`; and for `account.delete`
`refund_available` with `refund_cents`/`refund_open_until`, `payment_in_progress`) and its plain message. Both implementations follow the backend's rules: live sessions and paid mock interviews count
toward the 50 hours, the free mock doesn't, each session reports its seconds and AI cost once, and provider keys
are leased per session and renewed only when the backend says (`app_bridge/leases.py`).

Stand-ins: `FakeEngine` (demo mode), the silent demo voice. Not built yet: macOS system-audio
capture for live sessions (Windows uses WASAPI loopback), handing renewed keys to a stream that is already open,
packaging the engine as a single executable the shell finds next to itself.

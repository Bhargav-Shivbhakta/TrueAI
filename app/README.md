# TrueAI desktop app

Tauri 2 shell (Rust) + a plain TypeScript front end (Vite, no UI framework). It talks to the Python engine in
`../app_bridge` over stdin/stdout JSON lines: [docs/APP_BRIDGE.md](../docs/APP_BRIDGE.md).

```
app/
  src/            screens, state, audio, avatar, bridge client (TypeScript)
    screens/      signin, checkout, pass, profile, projects, views, home, consent, live, debrief, sessions, settings, mock-setup, mock-run
    state/        pure reducers for live, coding help and the mock interview (unit-tested)
    lib/bridge.ts the protocol client; transport.ts carries its lines (Tauri events, or a dev-only WebSocket)
    styles/       design.css = the approved screens, verbatim; app.css = what the app adds
  src-tauri/      Rust: starts the engine, forwards lines, macOS Screen Recording check, capabilities, Info.plist
  public/         avatar models, lip-sync model, microphone worklet (all served locally; no CDN anywhere)
  tests/          vitest: reducers, bridge client, router, escaping, shell/CSP/permission checks
```

## Run

```
npm ci
npm run tauri:dev          # needs Rust, and on Linux the webkit2gtk 4.1 development packages
npm test                   # unit tests (vitest)
npm run build              # type check + production bundle in dist/
cd src-tauri && cargo check
```

Demo mode (no accounts, no AI calls, scripted interviewer): `TRUEAI_ENGINE_CMD="python -m app_bridge --engine fake" npm run tauri:dev`.

## Dependencies and licences

Shipped in the app (all permissive):

| Package | Licence | Used for |
| --- | --- | --- |
| `@interviewflowai/talking-avatar` | MIT | the interviewer's 3D face, lip-sync driven by the interviewer's audio |
| `three` | MIT | rendering for the avatar |
| Microsoft Rocketbox avatars (`public/avatars/*.glb`) | MIT | the two built-in interviewer avatars (see `LICENSE-rocketbox.txt`) |
| `url` (Rust; checks the payment address) | MIT OR Apache-2.0 | `open_checkout_url` only opens checkout.stripe.com pages |
| `@tauri-apps/api`, `plugin-global-shortcut`, `plugin-opener` | MIT OR Apache-2.0 | talking to the shell, the capture hotkey, opening system settings |
| Newsreader, Schibsted Grotesk (`src/assets/fonts`) | SIL OFL 1.1 | type (self-hosted; licence texts alongside) |
| Rust: `tauri` 2, `tauri-plugin-*`, `serde`, `serde_json` and their dependencies | MIT / Apache-2.0 / Unicode-3.0 / BSD / ISC / Zlib | the shell |

Notes: Tauri's own dependency tree includes four MPL-2.0 crates (`cssparser`, `selectors`, `dtoa-short`,
`option-ext`; file-level copyleft, unmodified, not a licence the gate blocks). Development only, not shipped:
vite, vitest, typescript, jsdom (MIT/BSD/Apache), lightningcss (MPL-2.0), the Tauri CLI. No GPL, AGPL or SSPL anywhere.

## Notes for contributors

- The window is visible by design. `tests/shell-config.test.ts` and `tools/compliance_check.py` fail on any
  capture-exclusion or click-through setting.
- Every screen needs its empty, error and loading state, a keyboard path, visible focus and a small-window layout.
- The package lock file is cleaned of registry addresses (`scripts/clean-lock.mjs`, run by `npm run lock`) so the
  repository's network-host check only sees hosts the product really calls.

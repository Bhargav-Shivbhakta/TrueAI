# Architecture

The full company and system architecture lives in the "TrueAI - company and system architecture" doc. Rules for every change are in [CONTRIBUTING.md](../CONTRIBUTING.md).

- Desktop app (Tauri) + core engine (Python) on the user's laptop hold all user content.
- AI providers (speech-to-text, Claude) are called directly under zero-retention terms.
- The backend handles accounts, billing, usage hours and short-lived provider keys only.

## Desktop app (Phase 4)

`app/` is the Tauri 2 shell and the TypeScript screens; `app_bridge/` is the Python engine it starts as a child
process and talks to over stdin/stdout JSON lines. See [APP_BRIDGE.md](APP_BRIDGE.md) for the protocol and why it is a
pipe and not a local server. The app is always visible on screen and in screen shares; there is no window-hiding code
and `app/tests/shell-config.test.ts` and the compliance gate fail the build if any appears.

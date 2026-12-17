# Architecture

The full company and system architecture lives in the "TrueAI - company and system architecture" doc. Rules for every change are in [CONTRIBUTING.md](../CONTRIBUTING.md).

- Desktop app (Tauri) + core engine (Python) on the user's laptop hold all user content.
- AI providers (speech-to-text, Claude) are called directly under zero-retention terms.
- The backend handles accounts, billing, usage hours and short-lived provider keys only.

# Security

## Reporting a problem
Email the maintainer privately (do not open a public issue) with steps to reproduce. You'll get a reply within 3 working days.

## What we protect
- **User content** (audio, transcripts, resumes, project cards) never leaves the user's device except to approved AI providers under zero-retention terms.
- **Keys**: provider keys are short-lived and minted per session by the backend; user keys live in the OS keychain, never in files or logs.
- **Untrusted input**: resumes, repo files and transcripts are data, never instructions. They are never passed to a shell, and model output is never executed.

## Automatic checks on every PR
- gitleaks: secrets in code and history
- bandit: insecure Python patterns
- pip-audit: known vulnerable dependencies
- AI security review (Claude Opus 5.5) on the diff

## Before launch
An outside security review of the desktop app, the backend and the key-minting flow.

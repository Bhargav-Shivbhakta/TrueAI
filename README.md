# Interview Copilot - Phase 1: Profile engine

Builds what the copilot knows about the candidate:

1. **Resume -> profile.** Reads a PDF, DOCX, TXT or MD resume and extracts a structured profile without adding anything.
2. **GitHub repo or project folder -> project card.** Reads the code, README, configs and the candidate's own commits. Writes a card covering what the project does, the stack, the architecture, what the candidate built, hard problems, design decisions, metrics, and likely interview questions with answer points.
3. **User review.** Every card lists the facts the candidate must confirm. Nothing counts as confirmed until the user says so.
4. **Live context.** Combines the profile, the cards and the target job into one block that gets prompt-cached for every live question.

Everything is stored on the user's computer in `~/.interview_copilot/`. Nothing goes to our servers.

## Setup

```
pip install -e .
set ANTHROPIC_API_KEY=sk-ant-...        (macOS/Linux: export ...)
set GITHUB_TOKEN=ghp_...                (optional: private repos, 5,000 requests/hour)
```

## Use

```
copilot resume my_resume.pdf
copilot repo https://github.com/you/project --github-user you
copilot folder ./some_project --name "Capstone"
copilot show
copilot confirm                  # confirm the profile after editing profile.json
copilot confirm project-id       # confirm a card after editing it
copilot context --job job.txt    # see exactly what live answers will use
copilot delete-all               # wipe everything from this computer
```

Each command prints its token usage and approximate cost at Opus 5.5 list prices.

## How the repo reader picks files

A repo can be far bigger than a model's context, so files are ranked and read until a budget (~100k tokens by default) runs out:

1. README files
2. Files the candidate changed in their own commits (+40 priority)
3. Manifests and configs (package.json, requirements.txt, Dockerfile, ...)
4. Docs
5. Entry points (main, app, server, api, ...), then other source, with tests last

Skipped: node_modules, build output, lockfiles, binaries, images and media. Files over 40k characters keep their start and end. The whole repo downloads as one zip, so a card uses only about 5-35 GitHub requests.

## Settings (environment variables)

| Variable | Default | Meaning |
| --- | --- | --- |
| `COPILOT_MODEL_TOP` | `claude-opus-5-5` | model for profiles and cards |
| `COPILOT_MODEL_FAST` | `claude-haiku-5-5` | model for question detection (Phase 2) |
| `COPILOT_DATA_DIR` | `~/.interview_copilot` | where everything is stored |
| `COPILOT_REPO_CHAR_BUDGET` | `400000` | how much of a repo to read |

## Tests

```
pip install -e .[dev]
pytest
```

## Next phases

- **Phase 2:** live engine (audio capture, streaming speech-to-text, question detection, streamed answers grounded in the cards, consent checkbox)
- **Phase 3:** mock interviews and debriefs
- **Phase 4:** desktop app (Tauri), billing, usage cap and refunds. The app shell is in `app/` and its engine bridge in `app_bridge/` (see [docs/APP_BRIDGE.md](docs/APP_BRIDGE.md), [app/README.md](app/README.md)).

## GitHub and auto-merge

One-time setup (creates a private repo, pushes this code, turns on auto-merge, protects `main`):

```
.\setup_github.ps1 -Repo TrueAI      # Windows PowerShell
./setup_github.sh TrueAI             # macOS/Linux
```

After that, every change goes through a pull request. CI runs the tests on Windows, macOS and Linux. When the `ci-passed` check is green, the PR squash-merges by itself and the branch is deleted. If a test fails, nothing merges. Dependabot opens weekly dependency PRs, which auto-merge the same way.

Quality targets for the Live engine: [docs/QUALITY_METRICS.md](docs/QUALITY_METRICS.md).

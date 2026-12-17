"""Settings. Override any of these with environment variables."""

import os
from pathlib import Path

# Models (Claude API model IDs)
MODEL_TOP = os.getenv("COPILOT_MODEL_TOP", "claude-opus-5-5")     # answers, project cards
MODEL_CODING = os.getenv("COPILOT_MODEL_CODING", "claude-opus-5-5")  # live coding help (vision)
MODEL_FAST = os.getenv("COPILOT_MODEL_FAST", "claude-haiku-5-5")  # question detection

# Keys - read from the environment, never stored by the app
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")  # needed for private repos and higher rate limits

# Everything the user owns lives on their own machine
DATA_DIR = Path(os.getenv("COPILOT_DATA_DIR", Path.home() / ".interview_copilot"))

# How much of a repo we read for one project card (characters, ~4 chars per token)
REPO_CHAR_BUDGET = int(os.getenv("COPILOT_REPO_CHAR_BUDGET", "400000"))
MAX_FILE_CHARS = 40_000

# Live coding help. The global hotkey itself is registered by the desktop app (Phase 4); this is only its name.
CAPTURE_HOTKEY = os.getenv("COPILOT_CAPTURE_HOTKEY", "CommandOrControl+Shift+Space")
IMAGE_MAX_SIDE = int(os.getenv("COPILOT_IMAGE_MAX_SIDE", "1568"))          # px, long side sent to Claude
IMAGE_MAX_BYTES = int(os.getenv("COPILOT_IMAGE_MAX_BYTES", str(3_500_000)))  # processed image (API limit is 5 MB)
UPLOAD_MAX_BYTES = 25_000_000                                               # largest file we will open
PROBLEM_TEXT_MAX_CHARS = 20_000

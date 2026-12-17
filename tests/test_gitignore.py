import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_coverage_data_is_ignored_and_untracked():
    ignored = subprocess.run(["git", "check-ignore", "-q", ".coverage"], cwd=ROOT).returncode == 0
    tracked = subprocess.run(["git", "ls-files", "--error-unmatch", ".coverage"], cwd=ROOT,
                             capture_output=True).returncode == 0
    assert ignored and not tracked

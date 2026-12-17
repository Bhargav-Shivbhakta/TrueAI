"""Consent lock. Live transcription cannot start without a consent record for the session.

The log is stored only on the user's device (one JSON line per record), so the user has
proof the step happened and the company never holds it.
"""

import datetime as dt
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from copilot_core import config

CONSENT_STATEMENT = "The interviewer agreed to this session being transcribed."


class ConsentRequired(RuntimeError):
    """Raised when live mode is started without the consent checkbox."""


@dataclass
class ConsentRecord:
    session_id: str
    confirmed: bool
    statement: str
    timestamp: str


class ConsentLog:
    def __init__(self, path: Path | None = None):
        self.path = Path(path or config.DATA_DIR / "consent_log.jsonl")
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def record(self, session_id: str, confirmed: bool) -> ConsentRecord:
        rec = ConsentRecord(session_id=session_id, confirmed=bool(confirmed), statement=CONSENT_STATEMENT,
                            timestamp=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(asdict(rec)) + "\n")
        return rec

    def records(self) -> list[ConsentRecord]:
        if not self.path.exists():
            return []
        out = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                out.append(ConsentRecord(**json.loads(line)))
        return out

    def has_consent(self, session_id: str) -> bool:
        """True only if the LATEST record for this session is a confirmation."""
        latest = None
        for rec in self.records():
            if rec.session_id == session_id:
                latest = rec
        return bool(latest and latest.confirmed)


def require_consent(session_id: str, log: ConsentLog) -> None:
    if not log.has_consent(session_id):
        raise ConsentRequired(
            f"Live mode is locked for session {session_id}: tick '{CONSENT_STATEMENT}' first.")

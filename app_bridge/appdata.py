"""Small files the app keeps on the user's computer next to the profile: settings, the job and views, sessions.

Everything is plain JSON under the data directory (UTF-8). Nothing here is ever sent anywhere.
"""

import json
import re
import uuid
from pathlib import Path

DEFAULT_SETTINGS = {
    "confirm_before_capture": True,   # show the window title and ask before each capture
    "capture_mode": "auto",           # auto | pick | whole
    "language": "Python",             # language for coding help
    "interviewer": "maya",            # default mock interviewer
}
VIEW_FIELDS = (
    ("why_job", "Why this job?", ""),
    ("best_at", "What are you best at?", ""),
    ("improving", "What are you working on getting better at?", "Something true you're actively improving, and how."),
    ("future", "Where do you want to be in a few years?", "For example: leading the design of a service end to end."),
)
SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


class AppData:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    # --- settings ---
    def settings(self) -> dict:
        saved = _read(self.root / "app_settings.json", {})
        return {**DEFAULT_SETTINGS, **{k: v for k, v in saved.items() if k in DEFAULT_SETTINGS}}

    def update_settings(self, changes: dict) -> dict:
        current = self.settings()
        for k, v in changes.items():
            if k in DEFAULT_SETTINGS and type(v) is type(DEFAULT_SETTINGS[k]):
                current[k] = v
        _write(self.root / "app_settings.json", current)
        return current

    # --- the job and the user's own views ---
    def job(self) -> dict:
        saved = _read(self.root / "job.json", {})
        views = saved.get("views", {})
        return {"title": saved.get("title", ""), "description": saved.get("description", ""),
                "description_lines": len([x for x in saved.get("description", "").splitlines() if x.strip()]),
                "expected_questions": saved.get("expected_questions", []),
                "views": [{"key": k, "label": label, "hint": hint, "text": views.get(k, "")}
                          for k, label, hint in VIEW_FIELDS]}

    def save_job(self, title: str, description: str | None, views: dict) -> dict:
        saved = _read(self.root / "job.json", {})
        saved["title"] = title.strip()
        if description is not None:
            saved["description"] = description
        saved["views"] = {k: str(views.get(k, "")).strip() for k, _l, _h in VIEW_FIELDS}
        _write(self.root / "job.json", saved)
        return self.job()

    # --- sessions (live and mock), newest first ---
    @property
    def sessions_dir(self) -> Path:
        return self.root / "sessions"

    def _session_path(self, session_id: str) -> Path:
        if not SAFE_ID.match(session_id):
            raise ValueError("That session id is not valid.")
        return self.sessions_dir / f"{session_id}.json"

    def save_session(self, record: dict) -> None:
        _write(self._session_path(record["id"]), record)

    def load_session(self, session_id: str) -> dict | None:
        path = self._session_path(session_id)
        return _read(path, None) if path.exists() else None

    def list_sessions(self) -> list[dict]:
        if not self.sessions_dir.exists():
            return []
        out = [r for r in (_read(p, None) for p in self.sessions_dir.glob("*.json")) if isinstance(r, dict)]
        return sorted(out, key=lambda r: r.get("started_at", ""), reverse=True)

    def delete_session(self, session_id: str) -> bool:
        path = self._session_path(session_id)
        existed = path.exists()
        path.unlink(missing_ok=True)
        return existed


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"

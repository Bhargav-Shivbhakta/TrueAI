"""App-wide methods: hello, settings, hours and refunds, audio check, the home screen, past sessions, consent."""

import datetime as dt
from pathlib import Path

from live.consent import CONSENT_STATEMENT

from . import PROTOCOL_VERSION, debrief_view
from .appdata import new_id
from .backend_client import BackendUnavailable
from .billing_view import billing, usage_view
from .protocol import BridgeError
from .service import Bridge, require

APP_VERSION = "0.1.0"


def register(b: Bridge) -> None:
    from copilot_core import config

    def hello(_p):
        return {"protocol": PROTOCOL_VERSION, "version": APP_VERSION, "engine": b.engine.name,
                "demo": b.engine.name == "fake", "hotkey": config.CAPTURE_HOTKEY,
                "consent_statement": CONSENT_STATEMENT, "free_minutes": 15}

    def settings_get(_p):
        flush_pending_usage(b)
        out = {"preferences": b.data.settings(), "hotkey": config.CAPTURE_HOTKEY, "refund": None, "usage": None,
               "account": None, "backend_error": None}
        try:
            out.update(**billing(b.backend), account=b.backend.account().__dict__)
        except Exception as e:   # the backend being down must never hide the user's own settings
            out["backend_error"] = str(e)
        return out

    def settings_set(p):
        return {"preferences": b.data.update_settings(require(p, "changes", dict))}

    def usage_get(_p):
        return billing(b.backend)

    def audio_check(_p):
        return b.engine.audio_status()

    def home_get(_p):
        job = b.data.job()
        cards = b.store.load_cards()
        needs = [{"id": c["id"], "name": c.get("name", c["id"]), "count": len(c.get("needs_confirmation", []))}
                 for c in cards if not c.get("confirmed_by_user")]
        profile = b.store.load_profile()
        questions = list(job.get("expected_questions", []))
        for c in cards:
            questions += [q.get("question", "") for q in c.get("likely_questions", [])]
        seen, expected = set(), []
        for q in questions:
            if q and q not in seen:
                seen.add(q)
                expected.append(q)
        try:
            usage, usage_error = usage_view(b.backend.hours()), None
        except Exception as e:
            usage, usage_error = None, str(e)
        try:
            email = b.backend.account().email
        except Exception:
            email = ""
        return {"name": (profile.get("name") or "").split(" ")[0], "has_profile": bool(profile), "account_email": email,
                "job_title": job["title"], "usage": usage, "usage_error": usage_error,
                "projects": {"total": len(cards), "confirmed": len(cards) - len(needs), "needs": needs},
                "audio": b.engine.audio_status(), "expected_questions": expected[:5],
                "recent": [_summary(r) for r in b.data.list_sessions()[:3]]}

    def sessions_list(_p):
        return {"sessions": [_summary(r) for r in b.data.list_sessions()]}

    def sessions_get(p):
        rec = _load(b, require(p, "id"))
        rec["when"] = when_label(rec.get("started_at", ""))
        return debrief_view.session_view(rec, b.store.load_cards())

    def sessions_delete(p):
        sid = require(p, "id")
        if b.live is not None and b.live.session_id == sid:
            raise BridgeError("session_active", "That session is still running. End it first.")
        return {"deleted": b.data.delete_session(sid)}

    def sessions_export(p):
        rec = _load(b, require(p, "id"))
        rec["when"] = when_label(rec.get("started_at", ""))
        view = debrief_view.session_view(rec, b.store.load_cards())
        folder = Path.home() / "Downloads"
        folder.mkdir(parents=True, exist_ok=True)
        safe = "".join(ch if ch.isalnum() or ch in " -_" else "" for ch in view["title"]).strip() or "session"
        path = folder / f"TrueAI {safe}.txt"
        path.write_text(debrief_view.export_text(view), encoding="utf-8")
        return {"path": str(path)}

    def consent_prepare(_p):
        """A new session id for the consent screen. Nothing is recorded until the box is ticked."""
        return {"session_id": new_id("live"), "statement": CONSENT_STATEMENT}

    def consent_record(p):
        rec = b.consent.record(require(p, "session_id"), bool(p.get("confirmed")))
        return {"confirmed": rec.confirmed, "timestamp": rec.timestamp}

    b.methods.update({
        "app.hello": hello, "settings.get": settings_get, "settings.set": settings_set, "usage.get": usage_get,
        "audio.check": audio_check, "home.get": home_get, "sessions.list": sessions_list,
        "sessions.get": sessions_get, "sessions.delete": sessions_delete, "sessions.export": sessions_export,
        "consent.prepare": consent_prepare, "consent.record": consent_record})


def flush_pending_usage(b: Bridge) -> None:
    """Send the time of sessions that ended while the backend was unreachable. Each is sent once (the backend
    ignores a session id it already has)."""
    for rec in b.data.list_sessions():
        pending = rec.get("usage_pending")
        if rec.get("usage_reported") is not False or not isinstance(pending, dict):
            continue
        try:
            b.backend.report_usage(rec["id"], pending["kind"], pending["seconds"], pending["ai_cost_usd"])
        except BackendUnavailable:
            return   # still unreachable: try again next time
        except Exception:
            pass     # refused (for example the pass ended): sending it again won't change that
        rec["usage_reported"] = True
        rec.pop("usage_pending", None)
        b.data.save_session(rec)


def _load(b: Bridge, sid: str) -> dict:
    try:
        rec = b.data.load_session(sid)
    except ValueError:
        rec = None
    if rec is None:
        raise BridgeError("not_found", "That session isn't on this computer any more.")
    return rec


def when_label(iso: str, now: dt.datetime | None = None) -> str:
    try:
        d = dt.datetime.fromisoformat(iso)
    except ValueError:
        return ""
    now = now or dt.datetime.now(d.tzinfo)
    if d.date() == now.date():
        return "Today"
    return f"{d:%b} {d.day}"


def _summary(rec: dict) -> dict:
    minutes = max(1, round(rec.get("elapsed_s", 0) / 60))
    unit = "minute" if minutes == 1 else "minutes"
    kind = "Mock interview" if rec.get("kind") == "mock" else "Live session"
    return {"id": rec["id"], "title": rec.get("title", kind), "kind": rec.get("kind", "live"),
            "label": f"{kind}, {when_label(rec.get('started_at', ''))}, {minutes} {unit}",
            "started_at": rec.get("started_at", "")}

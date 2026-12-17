"""Live sessions: start (consent first), the streamed answers, coding help, capture target, stop.

Every live session starts through require_consent(): the consent screen records the tick, and the start call
checks it again before anything is listened to, captured or read.
"""

import base64
import binascii
import datetime as dt
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from live.answerer import Answerer, views_block
from live.capture import Capturer, WindowRef
from live.coding_help import CodingHelper
from live.consent import require_consent
from live.events import (
    CAPTURE_REQUEST,
    PASTE_IMAGE_REQUEST,
    PASTE_TEXT_REQUEST,
    UPLOAD_REQUEST,
    CodingRequest,
)
from live.session import AnswerRecord, LiveSession
from mock_interview.pricing import STT_USD_PER_MINUTE

from .backend_client import BackendRefused, BackendUnavailable
from .billing_view import usage_view
from .leases import Lease, measured_cost_usd
from .points import parse_points
from .protocol import BridgeError
from .service import Bridge, require

GENERAL = {"general knowledge", "approach", "your views", "honest answer"}
TICK_S = 5.0
LOW_HOURS = 0.25   # warn when 15 minutes are left


def answered_from(points: list[dict]) -> str:
    names = []
    for p in points:
        if p["source"] and p["source"].lower() not in GENERAL and p["source"] not in names:
            names.append(p["source"])
    kinds = {p["source"].lower() for p in points if p["source"]}
    if not names:
        return "Answered from general knowledge" if "general knowledge" in kinds else "Answered"
    if "approach" in kinds:
        return f"Answered with an approach, backed by {', '.join(names)}"
    return f"Answered from {', '.join(names)}"


class _EmittingDetector:
    """Wraps the question detector so the app hears about a question as soon as it is detected."""

    def __init__(self, inner, on_question):
        self.inner, self.on_question = inner, on_question

    def detect(self, text, recent=None):
        det = self.inner.detect(text, recent)
        if det.is_question:
            self.on_question(det)
        return det


@dataclass
class LiveRun:
    bridge: Bridge
    session: LiveSession
    feed: object
    capturer: Capturer
    title: str
    started_iso: str
    questions: list[dict] = field(default_factory=list)
    qid: int = 0
    coding_requests: int = 0
    stopped: threading.Event = field(default_factory=threading.Event)
    coding_lock: threading.Lock = field(default_factory=threading.Lock)
    warned_low: bool = False
    _stop_lock: threading.Lock = field(default_factory=threading.Lock)
    result: dict | None = None
    holder: dict = field(default_factory=dict)
    lease: Lease | None = None
    base_left: float | None = None   # hours left when the session started (before its own leases)
    llms: list = field(default_factory=list)

    @property
    def session_id(self) -> str:
        return self.session.session_id

    def stop(self, reason: str = "stopped") -> dict:
        with self._stop_lock:
            if self.result is not None:
                return self.result
            self.stopped.set()
            self.feed.stop()
            s = self.session
            s.ended_at = s.clock()
            hours = s.hours_used()
            b = self.bridge
            seconds = round(hours * 3600)
            cost = measured_cost_usd(self.llms, seconds, STT_USD_PER_MINUTE)
            reported, usage, pending = True, None, None
            try:
                usage = usage_view(b.backend.report_usage(self.session_id, "live", seconds, cost).hours)
            except BackendUnavailable:
                reported = False   # kept in the record: the time is sent next time
                pending = {"kind": "live", "seconds": seconds, "ai_cost_usd": cost}
            except BackendRefused:
                pass               # the backend has its own count from the leases it issued
            rec = {"id": self.session_id, "kind": "live", "title": self.title, "started_at": self.started_iso,
                   "elapsed_s": round(hours * 3600, 1), "ended_reason": reason, "hours": round(hours, 4),
                   "usage_reported": reported, "usage_pending": pending, "questions": self.questions,
                   "coding_requests": self.coding_requests,
                   "transcript": [{"speaker": u.speaker, "text": u.text, "start": u.start, "end": u.end}
                                  for u in s.transcript]}
            b.data.save_session(rec)
            with b.lock:
                if b.live is self:
                    b.live = None
            self.result = {"session_id": self.session_id, "hours_used": round(hours, 4), "usage": usage,
                           "usage_reported": reported, "reason": reason}
            b.emit("live.ended", self.result)
            return self.result


def register(b: Bridge) -> None:
    def current() -> LiveRun:
        run = b.live
        if run is None:
            raise BridgeError("no_live_session", "Start a live session first. Coding help works inside one, after "
                              "you've asked the interviewer.")
        return run

    # ---- start / stop ----
    def live_start_handler(p):
        sid = require(p, "session_id")
        require_consent(sid, b.consent)               # nothing below runs without the recorded tick
        with b.lock:
            if b.live is not None:
                raise BridgeError("already_running", "A live session is already running. End it first.")
            usage = b.backend.hours()
            if not usage.has_pass:
                raise BridgeError("no_pass", "Live sessions need a pass. Buy one, or try the free mock interview "
                                  "first.")
            if usage.hours_left <= 0:
                raise BridgeError("no_hours", "You've used all the hours on your pass. See Settings for your refund "
                                  "and what to do next.")
            job = b.data.job()
            views = {v["label"]: v["text"] for v in job["views"] if v["text"]}
            context = "\n\n".join(x for x in (b.store.context(job["title"] + "\n" + job["description"]),
                                              views_block(views)) if x)
            lease = Lease(b.backend, sid, "live")     # short-lived provider keys, billed per lease
            feed = b.engine.live_feed(lease.creds)
            started = dt.datetime.now().astimezone().isoformat(timespec="seconds")
            holder: dict = {}

            def on_question(det):
                run: LiveRun = holder["run"]
                run.qid += 1
                t = run.session.clock() - (run.session.started_at or 0)
                run.questions.append({"id": run.qid, "t": round(t, 1), "text": det.question, "qtype": det.qtype,
                                      "grounding": det.grounding, "gap": False, "status": "", "first_token_s": None})
                b.emit("live.question", {"id": run.qid, "text": det.question, "qtype": det.qtype,
                                         "grounding": det.grounding, "t": round(t, 1)})

            def on_token(tok):
                b.emit("live.token", {"id": holder["run"].qid, "text": tok})

            def on_answer(rec: AnswerRecord):
                run: LiveRun = holder["run"]
                points = parse_points(rec.text, rec.unsourced)
                q = run.questions[-1]
                q.update(gap=any(x["kind"] == "honest" for x in points), status=answered_from(points),
                         first_token_s=None if rec.first_token_latency is None else round(rec.first_token_latency, 2),
                         answer=rec.text)
                b.emit("live.answer", {"id": q["id"], "points": points, "qtype": rec.qtype, "grounding": rec.grounding,
                                       "first_token_s": q["first_token_s"], "total_s": round(rec.total_latency, 2)})

            capturer = Capturer(b.engine.capture_backend(), b.consent, sid)
            detector, answer_llm, coding_llm = b.engine.detector(), b.engine.answer_llm(), b.engine.coding_llm()
            session = LiveSession(
                _EmittingDetector(detector, on_question), Answerer(answer_llm, context),
                b.consent, session_id=sid, on_token=on_token, on_answer=on_answer, capturer=capturer,
                coding_helper=CodingHelper(coding_llm, context), clipboard=b.engine.clipboard(),
                on_coding_token=lambda t: b.emit("coding.token", {"request_id": holder.get("coding_id", ""),
                                                                  "text": t}))
            session.started_at = session.clock()
            run = LiveRun(b, session, feed, capturer, job["title"] or "Live session", started, lease=lease,
                          base_left=usage.hours_left, llms=[answer_llm, coding_llm, getattr(detector, "llm", None)])
            holder["run"] = run
            run.holder = holder
            b.live = run
        try:
            feed.start(session, lambda msg: b.emit("live.status", {"kind": "audio", "message": msg}))
        except Exception:
            with b.lock:
                b.live = None
            raise
        threading.Thread(target=_ticker, args=(run,), daemon=True, name="live-ticker").start()
        return {"session_id": sid, "hours_left": usage.hours_left, "demo": b.engine.name == "fake",
                "settings": b.data.settings()}

    def _ticker(run: LiveRun) -> None:
        base_left = run.base_left
        while not run.stopped.wait(TICK_S):
            try:
                if base_left is None:
                    base_left = b.backend.hours().hours_left
                if run.lease is not None:
                    run.lease.renew_if_due()
            except Exception:
                continue
            used = run.session.hours_used()
            left = max(0.0, base_left - used)
            b.emit("live.tick", {"elapsed_s": round(used * 3600), "hours_left": round(left, 2)})
            if left <= LOW_HOURS and not run.warned_low:
                run.warned_low = True
                b.emit("live.status", {"kind": "hours", "message": minutes_left_message(left)})
            if left <= 0:
                run.stop("hours")
                return

    def live_stop(_p):
        return current().stop("stopped")

    def live_pause(p):
        run = current()
        paused = bool(p.get("paused"))
        run.feed.pause(paused)
        b.emit("live.status", {"kind": "paused" if paused else "listening",
                               "message": "Paused. Nothing is being listened to." if paused else ""})
        return {"paused": paused}

    def live_refine(p):
        run = current()
        mode = p.get("mode")
        hints = {"shorter": "Keep it to 3 short points, one line each.",
                 "detail": "Give 5 or 6 points with one concrete detail in each."}
        if mode not in hints or not run.questions or not run.questions[-1].get("answer"):
            raise BridgeError("invalid_input", "There's no answer on screen to change yet.")
        q = run.questions[-1]
        b.emit("live.token", {"id": q["id"], "text": "", "restart": True})
        recent = [*run.session.recent_lines(), f"Candidate asks: {hints[mode]}"]
        parts = []
        for tok in run.session.answerer.stream(q["text"], q["qtype"], recent, grounding=q["grounding"]):
            parts.append(tok)
            b.emit("live.token", {"id": q["id"], "text": tok})
        text = "".join(parts).strip()
        points = parse_points(text)
        q.update(answer=text, status=answered_from(points))
        b.emit("live.answer", {"id": q["id"], "points": points, "qtype": q["qtype"], "grounding": q["grounding"],
                               "first_token_s": q["first_token_s"], "total_s": None})
        return {"id": q["id"]}

    # ---- coding help and the capture target ----
    def target_info(run: LiveRun) -> dict:
        cap = run.capturer
        prefs = b.data.settings()
        if prefs["capture_mode"] == "whole" and not cap.whole_screen:
            cap.choose_whole_screen()
        if cap.whole_screen:
            return {"kind": "screen", "title": "Your whole screen", "process": "", "source": "user", "id": None}
        if cap.target_source in ("", "auto") and prefs["capture_mode"] == "auto":
            cap.auto_select()
        t = cap.target
        if t is None:
            return {"kind": "none", "title": "", "process": "", "source": "", "id": None}
        return {"kind": "window", "title": t.title, "process": t.process, "source": cap.target_source, "id": t.id}

    def coding_target(_p):
        return target_info(current())

    def _win(w: WindowRef, kind: str = "") -> dict:
        return {"id": w.id, "title": w.title, "process": w.process, "kind": kind}

    def coding_windows(_p):
        run = current()
        ranked = run.capturer.candidates()
        suggested = [_win(w, c.kind) for c, w in ranked]
        ids = {w["id"] for w in suggested}
        wins = [w for w in run.capturer.windows() if w.id not in ids and "trueai" not in w.title.lower()]
        return {"suggested": suggested, "others": [_win(w) for w in wins]}

    def coding_choose(p):
        run = current()
        mode = p.get("mode")
        if mode == "whole":
            run.capturer.choose_whole_screen()
        elif mode == "window":
            wid = p.get("id")
            win = next((w for w in run.capturer.windows() if w.id == wid), None)
            if win is None:
                raise BridgeError("capture_failed", "That window is closed or minimized. Open it and pick again.")
            run.capturer.choose_window(win)
        elif mode == "auto":
            run.capturer.target, run.capturer.whole_screen, run.capturer.target_source = None, False, ""
        else:
            raise BridgeError("invalid_input", "Choose a window, your whole screen, or let TrueAI follow the platform.")
        b.data.update_settings({"capture_mode": {"auto": "auto", "window": "pick", "whole": "whole"}[mode]})
        return target_info(run)

    def coding_request(p):
        run = current()
        rid = require(p, "request_id")
        kind = require(p, "kind")
        if not run.coding_lock.acquire(blocking=False):
            raise BridgeError("busy", "Still working on the last request. Wait for it to finish.")
        tmp = None
        try:
            run.holder["coding_id"] = rid
            req = CodingRequest(kind, text=str(p.get("text") or ""), language=p.get("language") or
                                b.data.settings()["language"])
            title = ""
            if kind == CAPTURE_REQUEST:
                info = target_info(run)
                title = info["title"]
                b.emit("coding.status", {"request_id": rid, "phase": "capturing", "title": title})
            elif kind == UPLOAD_REQUEST:
                name = Path(require(p, "name")).name
                try:
                    data = base64.b64decode(require(p, "data_b64"), validate=True)
                except (binascii.Error, ValueError):
                    raise BridgeError("invalid_input", "That picture didn't arrive intact. Pick it again.") from None
                tmp = tempfile.TemporaryDirectory(prefix="trueai-photo-")
                path = Path(tmp.name) / name
                path.write_bytes(data)
                req.path = str(path)
            elif kind not in (PASTE_IMAGE_REQUEST, PASTE_TEXT_REQUEST):
                raise BridgeError("invalid_input", "TrueAI doesn't know that way of adding a problem.")
            b.emit("coding.status", {"request_id": rid, "phase": "thinking", "title": title})
            t0 = time.monotonic()
            help_ = run.session.handle_coding_request(req)
            run.coding_requests += 1
            return {"request_id": rid, "text": help_.text, "language": help_.language, "source": help_.source,
                    "sections": help_.sections, "unsourced": help_.unsourced, "title": title,
                    "seconds": round(time.monotonic() - t0, 1)}
        finally:
            if tmp is not None:
                tmp.cleanup()
            run.coding_lock.release()

    b.methods.update({"live.start": live_start_handler, "live.stop": live_stop, "live.pause": live_pause,
                      "live.refine": live_refine, "coding.target": coding_target, "coding.windows": coding_windows,
                      "coding.choose": coding_choose, "coding.request": coding_request,
                      "live.state": lambda _p: {"running": b.live is not None,
                                               "session_id": b.live.session_id if b.live else None}})


def minutes_left_message(hours_left: float) -> str:
    n = max(1, round(hours_left * 60))
    return f"About {n} {'minute' if n == 1 else 'minutes'} left on your pass."

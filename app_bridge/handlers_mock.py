"""Mock interviews: options, start (free session or pass), the interviewer's events, stop, then the debrief."""

import base64
import binascii
import datetime as dt
import json
import random
import threading
from dataclasses import dataclass

from mock_interview import events as mev
from mock_interview.debrief import build_debrief
from mock_interview.interviewer import Interviewer
from mock_interview.models import LEVELS, ROUNDS
from mock_interview.plan import DATA_DIR, build_plan
from mock_interview.quota import FREE_MINUTES, CostMeter, new_session_id
from mock_interview.voice import PERSONAS, get_persona

from .backend_client import BackendRefused, BackendUnavailable
from .leases import Lease
from .protocol import BridgeError
from .service import Bridge, require

AVATAR_FOR = {"maya": "female", "priya": "female", "daniel": "male", "marcus": "male"}
AUDIO_RATE = 24_000
TICK_S = 1.0


def area_groups() -> list[dict]:
    data = json.loads((DATA_DIR / "job_areas.json").read_text(encoding="utf-8"))
    questions = DATA_DIR / "questions"
    return [{"title": g["title"], "areas": [{"slug": a["slug"], "title": a["title"]} for a in g["areas"]
                                           if (questions / f"{a['slug']}.json").exists()]} for g in data["groups"]]


@dataclass
class MockRun:
    bridge: Bridge
    session_id: str
    interviewer: Interviewer
    parts: object
    account_id: str
    free: bool
    started_iso: str
    title: str
    stopped: threading.Event
    finished: bool = False
    lease: Lease | None = None

    def stop(self) -> None:
        self.interviewer.stop()
        self.parts.close()    # a listener waiting for the user's answer returns now


def register(b: Bridge) -> None:
    def options(_p):
        usage_ok, used = True, False
        try:
            acct = b.backend.account()
            used = not b.backend.free_mock_status().available
            usage_ok = acct.verified
        except Exception:
            pass   # the screen still opens; starting says what is wrong
        return {"groups": area_groups(), "levels": list(LEVELS), "rounds": list(ROUNDS), "free_minutes": FREE_MINUTES,
                "personas": [{"id": p.id, "name": p.name, "role": p.role, "avatar": AVATAR_FOR.get(p.id, "female")}
                             for p in PERSONAS.values()],
                "free_used": used, "verified": usage_ok, "demo": b.engine.name == "fake",
                "default_persona": b.data.settings()["interviewer"]}

    def start(p):
        with b.lock:
            if b.mock is not None:
                raise BridgeError("already_running", "A mock interview is already running. End it first.")
            persona = get_persona(p.get("persona") or b.data.settings()["interviewer"])
            minutes = int(p.get("minutes") or FREE_MINUTES)
            free = bool(p.get("free"))
            sid = new_session_id()
            acct = b.backend.account()
            started = dt.datetime.now().astimezone().isoformat(timespec="seconds")
            heard = lambda text, final: b.emit("mock.heard", {"text": text, "final": final})  # noqa: E731
            status = lambda msg: b.emit("mock.status", {"message": msg})  # noqa: E731
            if free:
                b.backend.claim_free_mock(sid, minutes)       # the backend allows one per account
            else:
                h = b.backend.hours()
                if not h.has_pass or h.hours_left <= 0:
                    raise BridgeError("no_hours", f"Mock interviews use your pass's hours, and there are none left. "
                                      f"Try the free {FREE_MINUTES}-minute mock interview, or see Settings.")
            parts = None
            try:
                lease = Lease(b.backend, sid, "free_mock" if free else "mock")
                parts = b.engine.mock_parts(persona, lease.creds, heard, status)
                job = b.data.job()
                ctx = b.store.context(job["title"])
                plan = build_plan(require(p, "area"), p.get("level") or "mid", p.get("round") or "behavioral", minutes,
                                  str(p.get("job_description") or ""), ctx, random.randrange(10_000), parts.fast_llm)
            except Exception:
                if parts is not None:
                    parts.close()
                if free:
                    _give_back(sid, 0)
                raise
            meter = CostMeter()
            meter.sync_llm(parts.fast_llm)

            def on_event(e: mev.Event) -> None:
                b.emit("mock.event", {"kind": e.kind, "t": e.t, "text": e.text, "data": e.data,
                                      "words": [{"word": w.word, "start": w.start, "end": w.end} for w in e.words]})

            def on_audio(chunk) -> None:
                b.emit("mock.audio", {"pcm_b64": base64.b64encode(chunk.audio).decode("ascii"),
                                      "sample_rate": AUDIO_RATE})

            iv = Interviewer(plan, persona, parts.voice, parts.listener, parts.fast_llm, meter, clock=parts.clock,
                             on_event=on_event, sink=on_audio)
            run = MockRun(b, sid, iv, parts, acct.account_id, free, started,
                          f"Mock interview: {plan.area_title}", threading.Event(), lease=lease)
            b.mock = run
        threading.Thread(target=_run, args=(run, meter, ctx), daemon=True, name="mock-run").start()
        threading.Thread(target=_ticker, args=(run,), daemon=True, name="mock-ticker").start()
        return {"session_id": sid, "persona": {"id": persona.id, "name": persona.name, "role": persona.role,
                                               "avatar": AVATAR_FOR.get(persona.id, "female")},
                "minutes": plan.minutes, "questions": len(plan.questions), "area_title": plan.area_title,
                "demo": b.engine.name == "fake", "free": free}

    def _give_back(sid: str, seconds: int) -> bool:
        """Tell the backend the free mock is over; it gives the free mock back if it ran under two minutes."""
        try:
            return b.backend.finish_free_mock(sid, seconds).given_back
        except (BackendUnavailable, BackendRefused):
            return False

    def _report(run: MockRun, seconds: int, cost_usd: float) -> dict | None:
        """Mock interviews count toward the pass's hours (the free one doesn't). None once it is sent."""
        kind = "free_mock" if run.free else "mock"
        try:
            b.backend.report_usage(run.session_id, kind, seconds, cost_usd)
        except BackendUnavailable:
            return {"kind": kind, "seconds": seconds, "ai_cost_usd": cost_usd}
        except BackendRefused:
            pass   # the backend counts the leases it issued for this session either way
        return None

    def _run(run: MockRun, meter: CostMeter, ctx: str) -> None:
        try:
            result = run.interviewer.run()
            debrief = build_debrief(result, ctx, run.parts.top_llm, meter)
            seconds = round(result.elapsed_s)
            pending = _report(run, seconds, round(meter.total_usd, 6))
            if run.free:
                _give_back(run.session_id, seconds)
            b.data.save_session({"id": run.session_id, "kind": "mock", "title": run.title,
                                 "started_at": run.started_iso, "elapsed_s": result.elapsed_s,
                                 "ended_reason": result.ended_reason, "mock": debrief.to_dict(),
                                 "usage_reported": pending is None, "usage_pending": pending})
            b.emit("mock.finished", {"session_id": run.session_id, "reason": result.ended_reason})
        except Exception:
            seconds = round(max(0.0, run.interviewer.elapsed()))
            _report(run, seconds, round(meter.total_usd, 6))
            given_back = run.free and _give_back(run.session_id, seconds)
            b.emit("mock.failed", {"message": "The mock interview stopped because of an error. "
                                              + ("Your free mock interview is back; " if given_back else "")
                                              + "try again."})
        finally:
            run.finished = True
            run.stopped.set()
            run.parts.close()
            with b.lock:
                if b.mock is run:
                    b.mock = None

    def _ticker(run: MockRun) -> None:
        while not run.stopped.wait(TICK_S):
            if run.lease is not None:
                run.lease.renew_if_due()
            iv = run.interviewer
            b.emit("mock.tick", {"elapsed_s": round(max(0.0, iv.elapsed()), 1),
                                 "remaining_s": round(max(0.0, iv.remaining()), 1)})

    def stop(_p):
        run = b.mock
        if run is None:
            return {"stopped": False}
        run.stop()
        return {"stopped": True}

    def mic(p):
        run = b.mock
        pipeline = getattr(getattr(run, "parts", None), "mic", None)
        if pipeline is None:
            return {}
        try:
            pipeline.feed(base64.b64decode(p.get("pcm_b64", ""), validate=True))
        except (binascii.Error, ValueError):
            pass   # a damaged audio chunk is dropped; the next one is fine
        return {}

    b.methods.update({"mock.options": options, "mock.start": start, "mock.stop": stop, "mock.mic": mic})

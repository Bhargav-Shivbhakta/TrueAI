import threading

import pytest

import app_bridge.handlers_live as hl
from app_bridge.backend_client import FakeBackendClient
from app_bridge.engine import FakeEngine
from tests._bridge_helpers import consent_and_start, error_code, make_bridge, png_b64


@pytest.fixture
def started(tmp_path):
    b, rec = make_bridge(tmp_path)
    sid = consent_and_start(b)
    yield b, rec, sid
    if b.live:
        b.live.stop()
    b.shutdown()


def test_live_is_locked_until_consent_is_recorded(tmp_path):
    b, _ = make_bridge(tmp_path)
    sid = b.call("consent.prepare", {})["session_id"]
    assert error_code(b, "live.start", {"session_id": sid}) == "consent_required"
    b.call("consent.record", {"session_id": sid, "confirmed": True})
    b.call("consent.record", {"session_id": sid, "confirmed": False})   # unticked again
    assert error_code(b, "live.start", {"session_id": sid}) == "consent_required"
    assert b.live is None
    for method in ("coding.request", "live.stop", "coding.target", "live.pause"):
        assert error_code(b, method, {"request_id": "r", "kind": "paste_text", "text": "x"}) == "no_live_session"


def test_start_streams_the_question_and_answer_in_order(started):
    b, rec, sid = started
    q = rec.wait("live.question", 2)
    ans = rec.wait("live.answer", 2)
    assert q[0]["text"].startswith("How did you keep the cache consistent") and q[0]["grounding"] == "experience"
    first = ans[0]
    assert [p["source"] for p in first["points"]] == ["Cache Service", "Cache Service", "Resume", "General knowledge"]
    assert ans[1]["points"][0]["kind"] == "honest"      # nothing in the profile: an honest line, not a guess
    tokens = [e for e in rec.named("live.token") if e["id"] == 1]
    assert "".join(t["text"] for t in tokens).startswith("I wrote through on every update")
    assert b.call("live.state", {}) == {"running": True, "session_id": sid}


def test_cannot_start_twice_or_without_hours(tmp_path):
    b, _ = make_bridge(tmp_path)
    consent_and_start(b)
    sid2 = b.call("consent.prepare", {})["session_id"]
    b.call("consent.record", {"session_id": sid2, "confirmed": True})
    assert error_code(b, "live.start", {"session_id": sid2}) == "already_running"
    b.live.stop()
    empty, _ = make_bridge(tmp_path / "two", backend=FakeBackendClient(hours_used=50))
    sid3 = empty.call("consent.prepare", {})["session_id"]
    empty.call("consent.record", {"session_id": sid3, "confirmed": True})
    assert error_code(empty, "live.start", {"session_id": sid3}) == "no_hours"


def test_stop_reports_hours_and_saves_the_session(started):
    b, rec, sid = started
    rec.wait("live.answer", 2)
    out = b.call("live.stop", {})
    assert out["session_id"] == sid and out["usage_reported"] is True
    assert b.backend.reports and b.backend.reports[0][0] == sid and b.backend.reports[0][2] == "live"
    saved = b.data.load_session(sid)
    assert len(saved["questions"]) == 2 and saved["questions"][1]["gap"] is True
    assert saved["questions"][0]["status"] == "Answered from Cache Service, Resume"
    assert b.live is None and rec.named("live.ended")[0]["session_id"] == sid
    view = b.call("sessions.get", {"id": sid})
    assert view["questions"][1]["add_to"] is not None


def test_stop_when_backend_is_down_keeps_the_session(tmp_path):
    b, _ = make_bridge(tmp_path)
    consent_and_start(b)
    b.backend.unreachable = True
    now = b.live.session.clock()
    b.live.session.clock = lambda: now + 36   # ten hundredths of an hour
    out = b.live.stop()
    assert out["usage_reported"] is False and b.data.load_session(out["session_id"])["usage_reported"] is False
    b.backend.unreachable = False
    b.call("settings.get", {})            # the hours that could not be sent are sent the next time we can
    assert b.backend.reports[-1][0] == out["session_id"]
    assert b.data.load_session(out["session_id"])["usage_reported"] is True
    n = len(b.backend.reports)
    b.call("settings.get", {})
    assert len(b.backend.reports) == n    # and never twice


def test_pause_and_refine(started):
    b, rec, _ = started
    rec.wait("live.answer", 2)
    assert b.call("live.pause", {"paused": True}) == {"paused": True}
    assert rec.named("live.status")[-1]["kind"] == "paused"
    b.call("live.pause", {"paused": False})
    assert error_code(b, "live.refine", {"mode": "poem"}) == "invalid_input"
    b.call("live.refine", {"mode": "shorter"})
    assert any(t.get("restart") for t in rec.named("live.token"))
    assert len(rec.named("live.answer")) == 3
    calls = b.live.session.answerer.llm.calls
    assert "Keep it to 3 short points" in calls[-1][1][-1]["text"]


def test_coding_text_and_photo_and_clipboard(started):
    b, rec, _ = started
    res = b.call("coding.request", {"request_id": "r1", "kind": "paste_text", "text": "Two Sum: indices"})
    assert res["language"] == "Python" and set(res["sections"]) >= {"Problem", "Approach", "Code"}
    assert "".join(t["text"] for t in rec.named("coding.token") if t["request_id"] == "r1").startswith("## Problem")
    res = b.call("coding.request", {"request_id": "r2", "kind": "upload", "name": "../shot.png",
                                    "data_b64": png_b64(), "language": "java"})
    assert res["source"] == "upload" and res["language"] == "Java"
    res = b.call("coding.request", {"request_id": "r3", "kind": "paste_image"})
    assert res["source"] == "clipboard"
    assert b.live.coding_requests == 3
    assert error_code(b, "coding.request", {"request_id": "r4", "kind": "upload", "name": "a.png",
                                            "data_b64": "!!"}) == "invalid_input"
    assert error_code(b, "coding.request", {"request_id": "r5", "kind": "upload", "name": "a.png",
                                            "data_b64": png_b64()[:20] + "AAAA"}) in ("invalid_input", "internal")
    assert error_code(b, "coding.request", {"request_id": "r6", "kind": "telepathy"}) == "invalid_input"
    assert error_code(b, "coding.request", {"request_id": "r7", "kind": "paste_text", "text": "  "}) == "invalid_input"
    assert error_code(b, "coding.request", {"request_id": "r8", "kind": "paste_text", "text": "x",
                                            "language": "cobol"}) == "invalid_input"


def test_capture_shows_the_window_title_before_it_captures(started):
    b, rec, _ = started
    target = b.call("coding.target", {})
    assert target["kind"] == "window" and target["title"] == "Two Sum - LeetCode - Google Chrome"
    res = b.call("coding.request", {"request_id": "c1", "kind": "capture"})
    status = rec.named("coding.status")
    assert status[0] == {"request_id": "c1", "phase": "capturing", "title": target["title"]}
    assert status[1]["phase"] == "thinking" and res["source"] == "capture" and res["title"] == target["title"]
    assert b.live.capturer.backend.window_captures == [2]   # exactly one capture, of exactly that window


def test_capture_target_choices(started):
    b, _, _ = started
    wins = b.call("coding.windows", {})
    assert {w["title"] for w in wins["suggested"]} == {"Two Sum - LeetCode - Google Chrome", "Zoom Meeting"}
    assert [w["title"] for w in wins["others"]] == ["Inbox - Mail"]
    assert b.call("coding.choose", {"mode": "window", "id": 3})["title"] == "Zoom Meeting"
    assert b.data.settings()["capture_mode"] == "pick"
    assert b.call("coding.choose", {"mode": "whole"})["kind"] == "screen"
    assert b.call("coding.choose", {"mode": "auto"})["title"].startswith("Two Sum")
    assert error_code(b, "coding.choose", {"mode": "window", "id": 99}) == "capture_failed"
    assert error_code(b, "coding.choose", {"mode": "psychic"}) == "invalid_input"


def test_no_window_to_capture_is_a_plain_error(tmp_path):
    class Empty(FakeEngine):
        def capture_backend(self):
            from live.capture import FakeCaptureBackend
            return FakeCaptureBackend([])
    b, _ = make_bridge(tmp_path, engine=Empty(speed=0, token_delay_s=0))
    consent_and_start(b)
    assert b.call("coding.target", {})["kind"] == "none"
    assert error_code(b, "coding.request", {"request_id": "x", "kind": "capture"}) == "capture_failed"
    b.live.stop()


def test_only_one_coding_request_at_a_time(started):
    b, _, _ = started
    gate = threading.Event()
    orig = b.live.session.handle_coding_request
    b.live.session.handle_coding_request = lambda req: (gate.wait(3), orig(req))[1]
    t = threading.Thread(target=lambda: b.call("coding.request", {"request_id": "a", "kind": "paste_text",
                                                                  "text": "p"}))
    t.start()
    for _ in range(100):
        if b.live.coding_lock.locked():
            break
        threading.Event().wait(0.02)
    assert error_code(b, "coding.request", {"request_id": "b", "kind": "paste_text", "text": "p"}) == "busy"
    gate.set()
    t.join()


def test_answered_from_wording():
    pts = lambda *s: [{"source": x} for x in s]  # noqa: E731
    assert hl.answered_from(pts("Cache Service", "General knowledge")) == "Answered from Cache Service"
    assert hl.answered_from(pts("General knowledge")) == "Answered from general knowledge"
    assert hl.answered_from(pts("Approach", "Course Scheduler")) == (
        "Answered with an approach, backed by Course Scheduler")
    assert hl.answered_from(pts("")) == "Answered"


def test_hours_running_out_stops_the_session(tmp_path, monkeypatch):
    monkeypatch.setattr(hl, "TICK_S", 0.05)
    b, rec = make_bridge(tmp_path, backend=FakeBackendClient(hours_used=49.99))
    consent_and_start(b)
    now = b.live.session.clock()
    b.live.session.clock = lambda: now + 3600   # an hour passes
    ended = rec.wait("live.ended", timeout=5)
    assert ended[0]["reason"] == "hours" and b.live is None
    assert any(s["kind"] == "hours" for s in rec.named("live.status"))


def test_feed_failure_does_not_leave_a_zombie_session(tmp_path):
    from app_bridge.protocol import BridgeError

    class Bad(FakeEngine):
        def live_feed(self, backend):
            raise BridgeError("audio_unavailable", "no audio here")
    b, _ = make_bridge(tmp_path, engine=Bad(speed=0))
    sid = b.call("consent.prepare", {})["session_id"]
    b.call("consent.record", {"session_id": sid, "confirmed": True})
    assert error_code(b, "live.start", {"session_id": sid}) == "audio_unavailable"
    assert b.live is None

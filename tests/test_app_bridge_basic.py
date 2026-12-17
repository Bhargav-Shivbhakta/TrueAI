import json
from pathlib import Path

from app_bridge import appdata, backend_client, debrief_view
from app_bridge.backend_client import BackendUnavailable, FakeBackendClient
from app_bridge.handlers_basic import when_label
from app_bridge.points import parse_points
from tests._bridge_helpers import error_code, make_bridge


def test_hello_and_settings(tmp_path):
    b, _ = make_bridge(tmp_path)
    hello = b.call("app.hello", {})
    assert hello["demo"] is True and hello["hotkey"] == "CommandOrControl+Shift+Space"
    s = b.call("settings.get", {})
    assert s["usage"]["hours_left"] == 38.5 and "minus the AI cost" in s["refund"]["formula"]
    assert s["refund"]["refund_usd"] == 214.23
    assert b.call("settings.set", {"changes": {"language": "Java", "bogus": 1, "capture_mode": 5}}
                  )["preferences"]["language"] == "Java"
    assert b.data.settings()["capture_mode"] == "auto"   # wrong type ignored


def test_settings_still_load_when_backend_is_down(tmp_path):
    b, _ = make_bridge(tmp_path, backend=FakeBackendClient(unreachable=True))
    s = b.call("settings.get", {})
    assert s["usage"] is None and "could not reach" in s["backend_error"]
    assert b.call("home.get", {})["usage"] is None
    assert error_code(b, "usage.get") == "backend_unavailable"


def test_home_screen_data(tmp_path):
    b, _ = make_bridge(tmp_path)
    home = b.call("home.get", {})
    assert home["name"] == "Alex" and home["projects"] == {
        "total": 3, "confirmed": 2, "needs": [{"id": "course-scheduler", "name": "Course Scheduler", "count": 2}]}
    assert len(home["expected_questions"]) == 5 and len(home["recent"]) == 2
    assert home["recent"][0]["label"].startswith("Live session, Today, 42 minutes")


def test_home_screen_is_empty_for_a_new_user(tmp_path):
    b, _ = make_bridge(tmp_path, seed=False)
    home = b.call("home.get", {})
    assert home["has_profile"] is False and home["projects"]["total"] == 0 and home["recent"] == []


def test_audio_check_and_consent_prepare(tmp_path):
    b, _ = make_bridge(tmp_path)
    assert b.call("audio.check", {})["mic"]["state"] == "working"
    prep = b.call("consent.prepare", {})
    assert b.call("consent.record", {"session_id": prep["session_id"], "confirmed": True})["confirmed"] is True
    assert b.consent.has_consent(prep["session_id"])
    b.call("consent.record", {"session_id": prep["session_id"], "confirmed": False})
    assert not b.consent.has_consent(prep["session_id"])
    assert error_code(b, "consent.record", {}) == "invalid_input"


def test_sessions_list_get_export_delete(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    b, _ = make_bridge(tmp_path / "data")
    ids = [s["id"] for s in b.call("sessions.list", {})["sessions"]]
    assert ids == ["demo-live-1", "demo-mock-1"]
    view = b.call("sessions.get", {"id": "demo-live-1"})
    gap = next(q for q in view["questions"] if q["gap"])
    assert gap["add_to"]["id"] in ("cache-service", "course-scheduler") and "11 questions" in view["lede"]
    path = Path(b.call("sessions.export", {"id": "demo-live-1"})["path"])
    assert path.parent == tmp_path / "Downloads" and "Transcript" in path.read_text(encoding="utf-8")
    assert b.call("sessions.delete", {"id": "demo-live-1"}) == {"deleted": True}
    assert error_code(b, "sessions.get", {"id": "demo-live-1"}) == "not_found"
    assert error_code(b, "sessions.get", {"id": "../../etc/passwd"}) == "not_found"


def test_mock_session_view_has_feedback(tmp_path):
    b, _ = make_bridge(tmp_path)
    view = b.call("sessions.get", {"id": "demo-mock-1"})
    assert view["kind"] == "mock" and view["mock"]["answers"] and view["questions"][0]["time"] == "Q1"
    assert view["mock"]["answers"][0]["feedback"]


def test_when_label():
    import datetime as dt
    now = dt.datetime(2026, 12, 17, 9, 0)
    assert when_label("2026-12-17T08:00:00", now) == "Today"
    assert when_label("2026-12-16T08:00:00", now) == "Dec 16"
    assert when_label("junk") == ""


def test_appdata_job_and_corrupt_files(tmp_path):
    d = appdata.AppData(tmp_path)
    assert d.job()["views"][0]["label"] == "Why this job?"
    d.save_job(" Backend ", "line1\n\nline2", {"why_job": " because "})
    job = d.job()
    assert job["title"] == "Backend" and job["description_lines"] == 2 and job["views"][0]["text"] == "because"
    (tmp_path / "app_settings.json").write_text("{broken", encoding="utf-8")
    assert d.settings()["capture_mode"] == "auto"
    assert d.list_sessions() == [] and d.load_session("abc") is None


def test_backend_client_fake_quota_and_formula():
    c = FakeBackendClient()
    assert c.try_claim_free_session("a", "s1", 15) and not c.try_claim_free_session("a", "s2", 15)
    c.release_free_session("a", "other")
    assert c.free_session_used("a")
    c.release_free_session("a", "s1")
    assert not c.free_session_used("a")
    u = c.report_usage("s", "live", 5400, 4.0)
    assert u.recorded and u.hours.hours_left == 37.0
    # a paid mock interview counts toward the 50 hours too; a repeated session id changes nothing
    assert c.report_usage("m", "mock", 3600, 1.0).hours.hours_left == 36.0
    assert not c.report_usage("m", "mock", 3600, 1.0).recorded
    assert backend_client.refund_formula(250).startswith("Refund = what you paid ($250)")
    down = FakeBackendClient(unreachable=True)
    try:
        down.account()
    except BackendUnavailable as e:
        assert "check your connection" in str(e)


def test_parse_points_sources_and_flags():
    text = ("I built it. [Project: Cache Service]\n- Write-through costs latency. [General knowledge]\n"
            "Not in your profile: rps.\nMake this yours: I like payments.\nI shipped it.")
    pts = parse_points(text, unsourced=["I shipped it."])
    assert [(p["kind"], p["source"], p["warn"]) for p in pts] == [
        ("point", "Cache Service", False), ("point", "General knowledge", False), ("honest", "", False),
        ("draft", "", False), ("point", "", True)]
    assert parse_points("") == [] and parse_points("Use a map. [Approach]")[0]["source"] == "Approach"


def test_debrief_view_edge_cases():
    rec = {"id": "x", "kind": "live", "title": "T", "elapsed_s": 30, "questions": [], "when": "Today"}
    v = debrief_view.live_view(rec, [])
    assert "No questions" in v["lede"] and v["next_steps"] == []
    rec["questions"] = [{"t": 1, "text": "Q?", "grounding": "knowledge", "gap": True}]
    v = debrief_view.live_view(rec, [{"id": "a", "name": "A", "one_liner": "q", "problem": ""}])
    assert "One had nothing" in v["lede"] and v["questions"][0]["add_to"]["id"] == "a"
    assert debrief_view.mmss(-3) == "00:00" and debrief_view.mmss(3725) == "62:05"
    assert json.dumps(debrief_view.export_text({"title": "t", "lede": "l", "questions": [], "transcript": [
        {"speaker": "candidate", "text": "hi"}]}))


def test_counts_read_naturally():
    from app_bridge.handlers_live import minutes_left_message
    from mock_interview.debrief import _rule_overall
    assert minutes_left_message(1 / 60) == "About 1 minute left on your pass."
    assert minutes_left_message(0.25) == "About 15 minutes left on your pass."
    assert _rule_overall({"questions_answered": 1, "avg_wpm": 140, "fillers_per_min": 1.0}).startswith(
        "You answered 1 question at")

import base64

import pytest

from app_bridge.backend_client import FakeBackendClient
from app_bridge.engine import FakeEngine
from tests._bridge_helpers import error_code, make_bridge

START = {"area": "software", "level": "mid", "round": "behavioral", "persona": "daniel", "free": True}


def test_options_list_areas_personas_and_quota(tmp_path):
    b, _ = make_bridge(tmp_path)
    o = b.call("mock.options", {})
    titles = [a["slug"] for g in o["groups"] for a in g["areas"]]
    assert "software" in titles and o["free_minutes"] == 15 and o["free_used"] is False
    assert {p["id"]: p["avatar"] for p in o["personas"]} == {"maya": "female", "daniel": "male", "priya": "female",
                                                             "marcus": "male"}


def test_free_mock_runs_to_a_debrief_and_uses_the_free_session(tmp_path):
    b, rec = make_bridge(tmp_path)
    out = b.call("mock.start", START)
    assert out["persona"]["name"] == "Daniel" and out["minutes"] == 15 and out["demo"] is True
    fin = rec.wait("mock.finished", timeout=15)[0]
    assert fin["session_id"] == out["session_id"]
    kinds = [e["kind"] for e in rec.named("mock.event")]
    assert kinds[0] == "state" and "caption" in kinds and "speaking_start" in kinds and kinds[-1] == "ended"
    first = next(e for e in rec.named("mock.event") if e["kind"] == "caption")
    assert "an AI interviewer" in first["text"]            # the AI disclosure comes first
    start = next(e for e in rec.named("mock.event") if e["kind"] == "speaking_start")
    assert start["words"][0]["word"] == "Hi," and start["words"][-1]["end"] > 5
    assert rec.named("mock.audio")[0]["sample_rate"] == 24000
    view = b.call("sessions.get", {"id": out["session_id"]})
    assert view["kind"] == "mock" and view["mock"]["answers"]
    assert b.mock is None
    assert b.backend.free_session_used("demo-account")
    assert error_code(b, "mock.start", START) == "quota"        # the second free one is refused, in plain words


def test_a_second_mock_cannot_start_while_one_runs(tmp_path):
    b, rec = make_bridge(tmp_path, engine=FakeEngine(speed=2000))
    b.call("mock.start", {**START, "free": False})
    assert error_code(b, "mock.start", START) == "already_running"
    assert b.call("mock.stop", {}) == {"stopped": True}
    rec.wait("mock.finished", timeout=15)
    assert b.call("mock.stop", {}) == {"stopped": False}


def test_stop_ends_early_with_the_reason(tmp_path):
    b, rec = make_bridge(tmp_path, engine=FakeEngine(speed=0))
    out = b.call("mock.start", {**START, "free": False})
    b.call("mock.stop", {})
    fin = rec.wait("mock.finished", timeout=15)[0]
    assert fin["reason"] in ("stopped", "completed") and fin["session_id"] == out["session_id"]


def test_unverified_account_and_no_hours(tmp_path):
    b, _ = make_bridge(tmp_path, backend=FakeBackendClient(verified=False))
    assert b.call("mock.options", {})["verified"] is False
    assert error_code(b, "mock.start", START) == "quota"
    assert b.mock is None
    b2, _ = make_bridge(tmp_path / "x", backend=FakeBackendClient(hours_used=50))
    assert error_code(b2, "mock.start", {**START, "free": False}) == "no_hours"
    assert error_code(b2, "mock.start", {**START, "area": "nope"}) == "invalid_input"


def test_failure_gives_the_free_session_back(tmp_path):
    class Broken(FakeEngine):
        def mock_parts(self, persona, backend, on_heard, on_status):
            parts = super().mock_parts(persona, backend, on_heard, on_status)

            class Boom:
                def listen(self, *a, **k):
                    raise RuntimeError("mic exploded")
            parts.listener = Boom()
            return parts
    b, rec = make_bridge(tmp_path, engine=Broken(speed=0))
    b.call("mock.start", START)
    msg = rec.wait("mock.failed", timeout=10)[0]["message"]
    assert "Your free mock interview is back" in msg and "mic exploded" not in msg
    assert not b.backend.free_session_used("demo-account") and b.mock is None


def test_ticker_and_mic_notifications(tmp_path):
    import app_bridge.handlers_mock as hm
    hm.TICK_S = 0.05
    b, rec = make_bridge(tmp_path, engine=FakeEngine(speed=20))
    b.call("mock.start", {**START, "free": False})
    tick = rec.wait("mock.tick", timeout=5)[0]
    assert tick["remaining_s"] <= 900
    assert b.call("mock.mic", {"pcm_b64": base64.b64encode(b"\x00\x01").decode()}) == {}   # demo has no mic pipeline
    b.call("mock.stop", {})
    rec.wait("mock.finished", timeout=15)
    hm.TICK_S = 1.0


@pytest.mark.parametrize("bad", ["***", ""])
def test_mic_ignores_damaged_chunks(tmp_path, bad):
    b, _ = make_bridge(tmp_path)
    assert b.call("mock.mic", {"pcm_b64": bad}) == {}

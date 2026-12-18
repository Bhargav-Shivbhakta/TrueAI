"""The app's backend client against the real backend (the FastAPI app in process, a temporary SQLite database),
and the fake against the same rules. No network."""

import pytest

pytest.importorskip("fastapi")

from _bridge_helpers import consent_and_start, make_bridge

from app_bridge.backend_client import (
    BackendRefused,
    BackendUnavailable,
    FakeBackendClient,
    FreeMockUnavailable,
    Hours,
)
from app_bridge.backend_http import HttpBackendClient, urllib_transport
from app_bridge.billing_view import refund_view, usage_view
from app_bridge.handlers_basic import flush_pending_usage
from app_bridge.leases import Lease, measured_cost_usd


def in_process(client):
    """The HttpBackendClient transport, over FastAPI's TestClient instead of a socket."""
    def send(method, path, body, headers):
        r = client.request(method, path, json=body, headers=headers)
        try:
            data = r.json()
        except ValueError:
            data = None
        return r.status_code, data if isinstance(data, dict) else None
    return send


@pytest.fixture
def http(env):
    headers, account_id = env.sign_in("cand@example.com")
    token = headers["Authorization"].split(" ", 1)[1]
    return HttpBackendClient(in_process(env.client), token, account_id, "cand@example.com"), headers


def test_before_a_pass_there_are_no_hours_and_no_refund(http):
    c, _ = http
    h = c.hours()
    assert h == Hours(False, 0, 0, None) and c.current_pass() == h
    assert c.refund_quote() is None
    t = c.terms()
    assert t.price_cents == 25000 and t.hours == 50 and t.days == 21 and "refund" in t.refund_formula
    assert c.account().email == "cand@example.com"
    with pytest.raises(BackendRefused) as e:
        c.session_credentials("live-abc", "live")
    assert e.value.status == 402 and e.value.code == "no_pass"


def test_pass_hours_usage_and_refund_quote(env, http):
    c, headers = http
    env.buy_pass(headers)
    h = c.hours()
    assert h.has_pass and h.cap_seconds == 50 * 3600 and h.left_seconds == 50 * 3600 and h.expires_at
    creds = c.session_credentials("live-1", "live")
    assert creds.session_id == "live-1" and creds.lease_seconds == 300 and creds.renew_after_seconds == 240
    assert creds.max_seconds == 50 * 3600 and creds.expires_at and creds.token("deepgram") == "fake-dg-live-1"
    rep = c.report_usage("live-1", "live", 3600, 3.0)
    assert rep.recorded and rep.session_id == "live-1" and rep.hours.left_seconds == 49 * 3600
    assert not c.report_usage("live-1", "live", 3600, 3.0).recorded     # idempotent per session id
    # a paid mock interview counts toward the 50 hours as well
    assert c.report_usage("mock-1", "mock", 1800, 0.5).hours.left_seconds == 48 * 3600 + 1800
    q = c.refund_quote()
    assert (q.paid_cents, q.ai_cost_micro_usd, q.refund_cents) == (25000, 3_500_000, 24650)
    v = refund_view(q)
    assert (v["paid_usd"], v["ai_cost_usd"], v["refund_usd"]) == (250.0, 3.5, 246.5)
    # the merged backend (PR #23) sends the per-kind breakdown, the window and the floors
    assert [(r["kind"], r["hours"], r["reported_usd"], r["counted_usd"], r["floor_usd_per_hour"], r["floor_applied"])
            for r in v["breakdown"]] == [("live", 1.0, 3.0, 3.0, 1.25, False), ("mock", 0.5, 0.5, 0.5, 0.54, False)]
    assert v["pass_open"] and v["open_until"] and not v["final"]
    assert "$1.25" in v["formula"] and "$0.54" in v["formula"]
    assert usage_view(c.hours())["hours_left"] == 48.5


def test_free_mock_claim_credentials_and_give_back(env, http):
    c, _ = http
    assert c.free_mock_status().available
    c.claim_free_mock("mock-free1", 15)
    assert not c.free_mock_status().available
    with pytest.raises(FreeMockUnavailable):
        c.claim_free_mock("mock-free2", 15)
    creds = c.session_credentials("mock-free1", "free_mock")
    assert 0 < creds.max_seconds <= 15 * 60
    assert c.report_usage("mock-free1", "free_mock", 60, 0.01).recorded
    done = c.finish_free_mock("mock-free1", 60)
    assert done.given_back and "back" in done.message
    assert c.free_mock_status().available


def test_free_mock_over_two_minutes_is_used(env, http):
    c, _ = http
    c.claim_free_mock("mock-f", 15)
    assert not c.finish_free_mock("mock-f", 300).given_back
    assert c.free_mock_status().used


def test_errors_are_plain_and_typed(env, http):
    c, _ = http
    bad = HttpBackendClient(in_process(env.client), "not-a-token", "x", "x@example.com")
    with pytest.raises(BackendRefused) as e:
        bad.hours()
    assert e.value.code == "signed_out" and "Sign in again" in e.value.message
    down = HttpBackendClient(lambda *a: (503, {"error": {"code": "x", "message": "Down for a minute."}}), "t", "a", "e")
    with pytest.raises(BackendUnavailable, match="Down for a minute"):
        down.hours()
    garbled = HttpBackendClient(lambda *a: (200, None), "t", "a", "e")
    with pytest.raises(BackendUnavailable):
        garbled.hours()
    with pytest.raises(ValueError):
        c.report_usage("s", "radio", 1, 0)
    with pytest.raises(ValueError):
        c.session_credentials("s", "radio")


def test_urllib_transport_needs_https_and_says_when_unreachable():
    with pytest.raises(ValueError):
        urllib_transport("http://api.example.org")
    send = urllib_transport("http://127.0.0.1:9", timeout_s=0.5)   # nothing listens on port 9
    with pytest.raises(BackendUnavailable, match="check your connection"):
        send("GET", "/v1/hours", None, {})


def test_the_bridge_runs_on_the_real_backend(env, http, tmp_path):
    """A whole live session through the bridge: consent, a lease, the time reported, the hours after it."""
    c, headers = http
    env.buy_pass(headers)
    b, _ = make_bridge(tmp_path, backend=c)
    assert b.call("usage.get", {})["usage"]["hours_left"] == 50.0
    sid = consent_and_start(b)
    assert env.minter.minted == [sid]                  # provider keys were leased for exactly this session
    env.clock.advance(minutes=30)
    out = b.call("live.stop", {})
    assert out["usage_reported"] and out["usage"]["has_pass"]
    assert c.report_usage(sid, "live", 1, 0).recorded is False      # the bridge already reported this session


def test_a_live_session_needs_a_pass(env, http, tmp_path):
    c, _ = http
    b, _ = make_bridge(tmp_path, backend=c)
    sid = b.call("consent.prepare", {})["session_id"]
    b.call("consent.record", {"session_id": sid, "confirmed": True})
    from app_bridge.protocol import BridgeError
    with pytest.raises(BridgeError) as e:
        b.call("live.start", {"session_id": sid})
    assert e.value.code == "no_pass"


def test_paid_mock_interviews_are_reported_against_the_pass(tmp_path):
    fake = FakeBackendClient()
    b, rec = make_bridge(tmp_path, backend=fake)
    b.call("mock.start", {"area": "software", "level": "mid", "round": "behavioral", "persona": "maya",
                          "free": False, "minutes": 15})
    b.call("mock.stop", {})
    rec.wait("mock.finished", timeout=15)
    assert [r[2] for r in fake.reports] == ["mock"]
    assert fake.leases and fake.leases[0][1] == "mock"


def test_offline_usage_is_kept_and_sent_once(tmp_path):
    fake = FakeBackendClient()
    b, _ = make_bridge(tmp_path, backend=fake)
    consent_and_start(b)
    fake.unreachable = True
    out = b.call("live.stop", {})
    assert not out["usage_reported"]
    fake.unreachable = False
    flush_pending_usage(b)
    flush_pending_usage(b)
    assert [r[0] for r in fake.reports] == [out["session_id"]]


def test_lease_renews_only_when_due_and_survives_refusals():
    fake = FakeBackendClient(renew_after_seconds=10)
    now = [0.0]
    lease = Lease(fake, "live-x", "live", clock=lambda: now[0])
    assert not lease.renew_if_due() and len(fake.leases) == 1
    now[0] = 10
    assert lease.renew_if_due() and len(fake.leases) == 2 and lease.renewals == 1
    now[0] = 25
    fake.unreachable = True
    assert not lease.renew_if_due()
    fake.unreachable, fake.has_pass = False, False
    assert not lease.renew_if_due() and lease.creds.session_id == "live-x"


def test_measured_cost_counts_tokens_and_speech():
    class L:
        model = "claude-haiku-5-5"

        def __init__(self):
            self.usage = {"input_tokens": 1_000_000, "output_tokens": 0}
    assert measured_cost_usd([L(), None, object()], 60, 0.01) > 0.01
    assert measured_cost_usd([], 120, 0.01) == 0.02


def test_fake_follows_the_backend_rules():
    nopass = FakeBackendClient(has_pass=False)
    assert nopass.hours() == Hours(False, 0, 0, None) and nopass.refund_quote() is None
    with pytest.raises(BackendRefused):
        nopass.report_usage("live-1", "live", 10, 0)
    with pytest.raises(BackendRefused):
        nopass.session_credentials("live-1", "live")
    with pytest.raises(BackendRefused):
        nopass.report_usage("mock-1", "free_mock", 10, 0)          # not the claimed free mock
    nopass.claim_free_mock("mock-1")
    assert nopass.session_credentials("mock-1", "free_mock").max_seconds == 900
    assert nopass.report_usage("mock-1", "free_mock", 10, 0).recorded
    assert nopass.finish_free_mock("mock-1", 10).given_back
    with pytest.raises(BackendRefused):
        nopass.finish_free_mock("mock-1", 10)
    with pytest.raises(BackendRefused):
        nopass.session_credentials("mock-9", "free_mock")
    with pytest.raises(FreeMockUnavailable):
        FakeBackendClient(verified=False).claim_free_mock("mock-2")
    spent = FakeBackendClient(hours_used=50)
    with pytest.raises(BackendRefused) as e:
        spent.session_credentials("live-2", "live")
    assert e.value.code == "hours_used"
    assert FakeBackendClient().terms().hours == 50 and FakeBackendClient().current_pass().has_pass
    with pytest.raises(ValueError):
        FakeBackendClient().report_usage("s", "radio", 1, 0)

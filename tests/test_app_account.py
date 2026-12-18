"""Sign-in, the session token store, checkout and refunds through the bridge: the demo accounts, the real backend
in process (a fake transport, a fake Stripe, a fake credential store), and the real `keyring` package with an
in-memory backend."""

import pytest

pytest.importorskip("fastapi")

from _bridge_helpers import Recorder, error_code, make_bridge

from app_bridge import __main__ as engine_main
from app_bridge.accounts import DEMO_EXPIRED_CODE, DEMO_LIMIT_EMAIL, DEMO_OFFLINE_EMAIL, AccountService
from app_bridge.backend_client import BackendRefused, BackendUnavailable, FakeBackendClient
from app_bridge.backend_http import urllib_transport
from app_bridge.engine import FakeEngine
from app_bridge.service import Bridge, to_bridge_error
from app_bridge.session_store import KeyringStore, MemoryStore, Saved, StoreUnavailable

# ---- the demo accounts (no backend address) ---------------------------------------------------------------------


def test_demo_starts_signed_in_and_signs_out_and_in_again(tmp_path):
    b, rec = make_bridge(tmp_path)
    assert b.call("auth.status", {}) == {"mode": "demo", "signed_in": True, "email": "alex@example.com",
                                         "remembered": False}
    assert b.call("auth.sign_out", {}) == {"server_notified": True}
    assert rec.named("auth.changed")[-1]["signed_in"] is False
    # signed out: no hours, no refund, and anything that needs an account says so in words
    assert b.call("usage.get", {})["usage"]["has_pass"] is False
    assert error_code(b, "mock.start", {"free": True}) == "signed_out"
    b.call("auth.request_code", {"email": "me@example.com"})
    out = b.call("auth.verify_code", {"email": "Me@Example.com", "code": " 123 456 "})
    assert out["signed_in"] and out["email"] == "me@example.com"
    assert rec.named("auth.changed")[-1]["email"] == "me@example.com"


def test_demo_error_states(tmp_path):
    b, _ = make_bridge(tmp_path)
    b.call("auth.sign_out", {})
    assert error_code(b, "auth.request_code", {"email": "nope"}) == "backend_refused"
    with pytest.raises(BackendUnavailable):
        b.call("auth.request_code", {"email": DEMO_OFFLINE_EMAIL})
    with pytest.raises(BackendRefused) as e:
        b.call("auth.request_code", {"email": DEMO_LIMIT_EMAIL})
    assert e.value.code == "too_many_codes" and e.value.data["retry_after_seconds"] == 300
    b.call("auth.request_code", {"email": "me@example.com"})
    with pytest.raises(BackendRefused) as e:
        b.call("auth.verify_code", {"email": "me@example.com", "code": "000000"})
    assert e.value.code == "bad_code" and e.value.data["tries_left"] == 4
    with pytest.raises(BackendRefused) as e:
        b.call("auth.verify_code", {"email": "me@example.com", "code": DEMO_EXPIRED_CODE})
    assert e.value.data == {"expired": True}
    for _ in range(4):
        with pytest.raises(BackendRefused):
            b.call("auth.verify_code", {"email": "me@example.com", "code": "999999"})
    with pytest.raises(BackendRefused) as e:
        b.call("auth.verify_code", {"email": "me@example.com", "code": "999999"})
    assert e.value.code == "too_many_tries"


def test_backend_refusals_reach_the_app_with_the_backends_own_code_and_words():
    err = to_bridge_error(BackendRefused(401, "bad_code", "That code didn't work.", {"tries_left": 3}))
    assert err.code == "backend_refused" and err.message == "That code didn't work."
    assert err.data == {"backend_code": "bad_code", "tries_left": 3}
    assert to_bridge_error(BackendRefused(402, "no_pass", "x")).code == "no_pass"


def test_signing_out_is_refused_while_a_session_runs(tmp_path):
    b, _ = make_bridge(tmp_path)
    b.mock = object()
    assert error_code(b, "auth.sign_out") == "session_active"
    assert error_code(b, "account.delete") == "session_active"
    assert b.call("auth.status", {})["signed_in"]


def test_demo_checkout_waits_then_activates_and_a_second_checkout_is_refused(tmp_path):
    b, _ = make_bridge(tmp_path, backend=FakeBackendClient(has_pass=False, checkout_polls=1))
    t = b.call("checkout.terms", {})
    assert t["price_usd"] == 250 and t["hours"] == 50 and t["days"] == 21
    c = b.call("checkout.start", {"terms_version": t["version"]})
    assert c["checkout_url"].startswith("https://checkout.stripe.com/")
    with pytest.raises(BackendRefused) as e:
        b.call("checkout.start", {"terms_version": t["version"]})
    assert e.value.code == "checkout_pending"
    assert b.call("checkout.status", {})["active"] is False
    assert b.call("checkout.status", {}) ["active"] is True
    assert b.call("checkout.status", {})["usage"]["hours_left"] == 50
    with pytest.raises(BackendRefused) as e:
        b.call("checkout.start", {"terms_version": t["version"]})
    assert e.value.code == "already_active"
    with pytest.raises(BackendRefused) as e:
        b.call("account.delete", {})
    assert e.value.code == "pass_open"
    r = b.call("refund.request", {})
    assert r == {"paid_usd": 250.0, "ai_cost_usd": 0.0, "refund_usd": 250.0, "pass_ended": True}
    assert b.call("usage.get", {})["usage"]["has_pass"] is False
    assert error_code(b, "refund.request") == "no_pass"
    b.call("account.delete", {})
    assert b.call("auth.status", {})["signed_in"] is False


def test_checkout_with_old_terms_is_refused(tmp_path):
    b, _ = make_bridge(tmp_path, backend=FakeBackendClient(has_pass=False))
    with pytest.raises(BackendRefused) as e:
        b.call("checkout.start", {"terms_version": "old"})
    assert e.value.code == "terms_changed"


# ---- the token store ----------------------------------------------------------------------------------------------

class FakeKeyringModule:
    """keyring's get_keyring(), over a dict, behind a backend of the right kind (the store talks to the backend)."""

    def __init__(self, backend=None):
        self.items = {}
        self._backend = backend or secure_backend(self.items)

    def get_keyring(self):
        return self._backend


def secure_backend(items, module="keyring.backends.SecretService", name="Keyring"):
    def delete(self, s, u):
        del items[(s, u)]
    cls = type(name, (), {"__module__": module, "__qualname__": name,
                          "get_password": lambda self, s, u: items.get((s, u)),
                          "set_password": lambda self, s, u, v: items.__setitem__((s, u), v),
                          "delete_password": delete})
    return cls()


def test_keyring_store_round_trips_and_clears():
    kr = FakeKeyringModule()
    s = KeyringStore(kr)
    assert s.load() is None
    s.save(Saved("tok-1", "acct-1", "a@example.com"))
    assert s.load() == Saved("tok-1", "acct-1", "a@example.com")
    assert "tok-1" in next(iter(kr.items.values()))       # one entry, in the credential store
    s.clear()
    assert s.load() is None
    s.clear()                                              # clearing twice is fine


@pytest.mark.parametrize("module,name", [("keyring.backends.fail", "Keyring"), ("keyring.backends.null", "Keyring"),
                                         ("keyrings.alt.file", "PlaintextKeyring")])
def test_keyring_store_refuses_a_backend_that_is_not_secure(module, name):
    cls = type(name, (), {"__module__": module})
    kr = FakeKeyringModule(cls())
    s = KeyringStore(kr)
    with pytest.raises(StoreUnavailable):
        s.save(Saved("t", "a", "e"))
    assert kr.items == {} and s.load() is None


def test_keyring_store_works_with_a_chainer_of_real_backends():
    items = {}
    chainer = type("ChainerBackend", (), {"__module__": "keyring.backends.chainer"})()
    chainer.backends = [type("Keyring", (), {"__module__": "keyring.backends.fail"})(),
                        secure_backend(items, "keyring.backends.Windows", "WinVaultKeyring")]
    s = KeyringStore(FakeKeyringModule(chainer))
    s.save(Saved("t", "a", "e"))
    assert s.load().token == "t" and items


def test_keyring_store_survives_a_corrupt_entry_and_a_failing_store():
    kr = FakeKeyringModule()
    kr.items[("TrueAI", "session")] = "not json"
    assert KeyringStore(kr).load() is None

    def boom(*_):
        raise OSError("locked")
    kr.get_keyring().set_password = boom
    with pytest.raises(StoreUnavailable):
        KeyringStore(kr).save(Saved("t", "a", "e"))


def test_the_real_keyring_package_with_an_in_memory_backend(monkeypatch):
    keyring = pytest.importorskip("keyring")
    from keyring.backend import KeyringBackend

    from app_bridge import session_store

    class InMemory(KeyringBackend):
        priority = 5

        def __init__(self):
            super().__init__()
            self.d = {}

        def get_password(self, service, username):
            return self.d.get((service, username))

        def set_password(self, service, username, password):
            self.d[(service, username)] = password

        def delete_password(self, service, username):
            self.d.pop((service, username))

    monkeypatch.setattr(session_store, "SECURE_BACKENDS", {f"{InMemory.__module__}.{InMemory.__qualname__}"})
    previous = keyring.get_keyring()
    keyring.set_keyring(InMemory())
    try:
        s = KeyringStore()
        s.save(Saved("tok", "acct", "a@example.com"))
        assert s.load() == Saved("tok", "acct", "a@example.com")
        s.clear()
        assert s.load() is None
    finally:
        keyring.set_keyring(previous)


def test_the_bare_system_has_no_store_and_says_so_without_writing_a_file(tmp_path, monkeypatch):
    keyring = pytest.importorskip("keyring")
    from keyring.backends import fail
    previous = keyring.get_keyring()
    keyring.set_keyring(fail.Keyring())
    monkeypatch.chdir(tmp_path)
    try:
        with pytest.raises(StoreUnavailable):
            KeyringStore().save(Saved("t", "a", "e"))
    finally:
        keyring.set_keyring(previous)
    assert list(tmp_path.iterdir()) == []


# ---- the real backend, in process ---------------------------------------------------------------------------------

def in_process(client, seen=None):
    def send(method, path, body, headers):
        if seen is not None:
            seen.append((method, path, headers.get("Authorization", "")))
        r = client.request(method, path, json=body, headers=headers)
        try:
            data = r.json()
        except ValueError:
            data = None
        return r.status_code, data if isinstance(data, dict) else None
    return send


@pytest.fixture
def live(env, tmp_path):
    store, seen = MemoryStore(), []
    rec = Recorder()
    svc = AccountService.live(in_process(env.client, seen), store)
    bridge = Bridge(rec, None, FakeEngine(speed=0, token_delay_s=0), tmp_path, accounts=svc)
    return bridge, rec, env, store, seen


def sign_in(bridge, env, email="cand@example.com"):
    env.clock.advance(minutes=2)
    bridge.call("auth.request_code", {"email": email})
    return bridge.call("auth.verify_code", {"email": email, "code": env.email.last_code(email)})


def test_live_starts_signed_out_with_public_terms_and_nothing_to_spend(live):
    bridge, _, _, store, _ = live
    assert bridge.call("auth.status", {}) == {"mode": "live", "signed_in": False, "email": "", "remembered": False}
    assert bridge.call("checkout.terms", {})["price_cents"] == 25000       # the terms are public
    assert bridge.call("usage.get", {})["usage"]["has_pass"] is False
    assert error_code(bridge, "checkout.start", {"terms_version": "x"}) == "signed_out"
    assert store.load() is None


def test_live_sign_in_keeps_the_token_in_the_store_and_never_sends_it_to_the_app(live):
    bridge, rec, env, store, seen = live
    out = sign_in(bridge, env)
    assert out == {"mode": "live", "signed_in": True, "email": "cand@example.com", "remembered": True}
    saved = store.load()
    assert saved.email == "cand@example.com" and len(saved.token) > 20
    assert saved.token not in str(rec.events) and saved.token not in str(out)
    bridge.call("usage.get", {})
    assert seen[-1][2] == f"Bearer {saved.token}"


def test_wrong_code_expired_code_and_too_many_codes_carry_the_backends_words(live):
    bridge, _, env, _, _ = live
    env.clock.advance(minutes=2)
    bridge.call("auth.request_code", {"email": "cand@example.com"})
    with pytest.raises(BackendRefused) as e:
        bridge.call("auth.verify_code", {"email": "cand@example.com", "code": "000000"})
    assert (e.value.status, e.value.code) == (401, "bad_code") and "didn't work" in e.value.message
    assert error_code(bridge, "auth.request_code", {"email": "cand@example.com"}) == "backend_refused"
    env.clock.advance(minutes=11)             # the code ran out
    with pytest.raises(BackendRefused) as e:
        bridge.call("auth.verify_code", {"email": "cand@example.com", "code": env.email.last_code("cand@example.com")})
    assert e.value.code == "bad_code"
    with pytest.raises(BackendRefused) as e:
        bridge.call("auth.request_code", {"email": "not an email"})
    assert e.value.code == "bad_email"
    assert bridge.call("auth.status", {})["signed_in"] is False


def test_too_many_wrong_tries_asks_for_a_new_code(live):
    bridge, _, env, _, _ = live
    env.clock.advance(minutes=2)
    bridge.call("auth.request_code", {"email": "cand@example.com"})
    for _ in range(5):
        with pytest.raises(BackendRefused):
            bridge.call("auth.verify_code", {"email": "cand@example.com", "code": "000000"})
    with pytest.raises(BackendRefused) as e:
        bridge.call("auth.verify_code", {"email": "cand@example.com", "code": "000000"})
    assert e.value.code == "too_many_tries"


def test_a_restart_restores_the_session_from_the_store(live, tmp_path):
    bridge, _, env, store, _ = live
    sign_in(bridge, env)
    again = AccountService.live(in_process(env.client), store)
    assert again.status() == {"mode": "live", "signed_in": True, "email": "cand@example.com", "remembered": True}
    assert again.current().hours().has_pass is False


def test_a_token_the_backend_no_longer_accepts_signs_the_app_out(live):
    bridge, rec, env, store, _ = live
    sign_in(bridge, env)
    env.client.post("/v1/auth/sign-out", headers={"Authorization": f"Bearer {store.load().token}"})  # elsewhere
    assert error_code(bridge, "usage.get") == "signed_out"
    assert store.load() is None
    assert rec.named("auth.changed")[-1]["signed_in"] is False
    assert bridge.call("usage.get", {})["usage"]["has_pass"] is False      # and the app keeps working, signed out


def test_sign_out_clears_the_store_and_revokes_the_token(live):
    bridge, _, env, store, _ = live
    sign_in(bridge, env)
    token = store.load().token
    assert bridge.call("auth.sign_out", {}) == {"server_notified": True}
    assert store.load() is None
    assert env.client.get("/v1/hours", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_sign_out_offline_still_signs_out_here_and_says_the_server_wasnt_told(tmp_path):
    def offline(*_):
        raise BackendUnavailable("down")
    store = MemoryStore()
    store.save(Saved("tok", "acct", "a@example.com"))
    svc = AccountService.live(offline, store)
    assert svc.status()["signed_in"]
    assert svc.sign_out() == {"server_notified": False}
    assert store.load() is None and not svc.status()["signed_in"]


def test_sign_in_without_a_credential_store_works_for_this_run_only(env, tmp_path):
    class NoStore(MemoryStore):
        def save(self, s):
            raise StoreUnavailable("none")
    svc = AccountService.live(in_process(env.client), NoStore())
    bridge = Bridge(Recorder(), None, FakeEngine(speed=0, token_delay_s=0), tmp_path, accounts=svc)
    out = sign_in(bridge, env)
    assert out["signed_in"] and out["remembered"] is False


def test_build_accounts_demo_by_default_and_https_only_for_a_real_address(monkeypatch):
    monkeypatch.delenv("TRUEAI_BACKEND_URL", raising=False)
    assert engine_main.build_accounts(lambda *_: None, "real").mode == "demo"
    assert engine_main.build_accounts(lambda *_: None, "fake", url="https://api.example.com").mode == "demo"
    assert engine_main.build_accounts(lambda *_: None, "real", demo_pass=False).current().hours().has_pass is False
    with pytest.raises(ValueError, match="https"):
        engine_main.build_accounts(lambda *_: None, "real", url="http://api.example.com", store=MemoryStore())
    svc = engine_main.build_accounts(lambda *_: None, "real", url="https://api.example.com", store=MemoryStore())
    assert svc.mode == "live" and not svc.status()["signed_in"]
    monkeypatch.setenv("TRUEAI_BACKEND_URL", "https://api.example.com/")
    assert engine_main.build_accounts(lambda *_: None, "real", store=MemoryStore()).mode == "live"
    urllib_transport("https://api.example.com")


def test_an_address_without_https_is_refused_by_the_engine_start(monkeypatch, tmp_path):
    monkeypatch.setenv("TRUEAI_BACKEND_URL", "http://api.example.com")
    monkeypatch.setenv("COPILOT_DATA_DIR", str(tmp_path))
    with pytest.raises(ValueError):
        engine_main.make_bridge(lambda *_: None, "real")



# ---- the policy backend's new fields (refund breakdown, window, floors, privacy, pass_ended) ----------------------

POLICY_QUOTE = {
    "paid_cents": 25000, "ai_cost_micro_usd": 4_000_000, "refund_cents": 24600, "pass_open": False,
    "refund_open_until": "2027-01-14T12:00:00+00:00", "final": True,
    "breakdown": {"live": {"seconds": 3600, "reported_ai_cost_micro_usd": 1_000_000,
                           "counted_ai_cost_micro_usd": 1_260_000, "floor_usd_per_hour": 1.26},
                  "mock": {"seconds": 7200, "reported_ai_cost_micro_usd": 2_800_000,
                           "counted_ai_cost_micro_usd": 2_800_000, "floor_usd_per_hour": 0.54}}}


def test_the_refund_quote_reads_the_breakdown_the_window_and_the_floors_from_the_backend():
    from app_bridge.backend_client import RefundQuote
    from app_bridge.billing_view import refund_view
    v = refund_view(RefundQuote.from_json(POLICY_QUOTE))
    assert v["breakdown"] == [
        {"kind": "live", "hours": 1.0, "reported_usd": 1.0, "counted_usd": 1.26, "floor_usd_per_hour": 1.26,
         "floor_applied": True},
        {"kind": "mock", "hours": 2.0, "reported_usd": 2.8, "counted_usd": 2.8, "floor_usd_per_hour": 0.54,
         "floor_applied": False}]
    assert (v["pass_open"], v["open_until"], v["final"], v["refund_usd"]) == (False, "2027-01-14", True, 246.0)
    assert "at least $1.26 of AI cost per hour of live sessions and $0.54 per hour of mock" in v["formula"]


def test_the_terms_floors_and_grace_days_are_read_not_hard_coded():
    from app_bridge.backend_client import PassTerms
    t = PassTerms.from_json({"version": "v", "text": "t", "price_cents": 25000, "hours": 50, "days": 21,
                             "refund_formula": "f", "refund_grace_days": 7,
                             "min_ai_cost_per_hour_usd": {"live": 2.0, "mock": 1.0}})
    assert t.refund_grace_days == 7 and t.floors_usd_per_hour == {"live": 2.0, "mock": 1.0}
    old = PassTerms.from_json({"version": "v", "text": "t", "price_cents": 1, "hours": 1, "days": 1,
                               "refund_formula": "f"})
    assert old.refund_grace_days is None and old.floors_usd_per_hour == {}


def test_a_report_after_the_pass_ended_is_dropped_quietly(caplog):
    import logging

    from app_bridge.backend_http import HttpBackendClient

    calls = []

    def send(method, path, body, headers):
        calls.append(path)
        return 409, {"error": {"code": "pass_ended", "message": "Your pass ended, so no more time can be recorded."}}
    c = HttpBackendClient(send, "tok", "a", "a@example.com")
    with caplog.at_level(logging.INFO):
        r = c.report_usage("live-1", "live", 60, 0.1)
    assert r.recorded is False and calls == ["/v1/usage"]
    assert "no more time can be recorded" in caplog.text


def test_a_window_after_expiry_still_quotes_and_a_closed_window_is_no_quote():
    from app_bridge.backend_http import HttpBackendClient
    answers = iter([(200, POLICY_QUOTE), (409, {"error": {"code": "refund_window_over", "message": "x"}}),
                    (404, {"error": {"code": "no_pass", "message": "x"}})])
    c = HttpBackendClient(lambda *_: next(answers), "tok", "a", "a@example.com")
    assert c.refund_quote().final is True
    assert c.refund_quote() is None and c.refund_quote() is None


def test_privacy_text_is_public_and_comes_from_the_backend(tmp_path):
    b, _ = make_bridge(tmp_path)
    assert "What we never keep" in b.call("privacy.get", {})["text"]
    b.call("auth.sign_out", {})
    assert b.call("privacy.get", {})["version"] == "demo"
    svc = AccountService.live(lambda m, p, body, h: (200, {"version": "2026", "text": "Words."}), MemoryStore())
    assert Bridge(Recorder(), None, FakeEngine(speed=0, token_delay_s=0), tmp_path / "x", accounts=svc).call(
        "privacy.get", {}) == {"version": "2026", "text": "Words."}


# ---- account deletion: the backend's three refusals -------------------------------------------------------------

def _delete_refusal(bridge):
    from app_bridge.protocol import BridgeError
    try:
        bridge.call("account.delete", {})
    except BridgeError as e:
        return e
    except Exception as e:
        return to_bridge_error(e)
    raise AssertionError("account.delete did not fail")


def test_demo_delete_is_refused_while_a_refund_or_a_payment_is_still_open(tmp_path):
    b, _ = make_bridge(tmp_path, backend=FakeBackendClient(has_pass=False, ended_refund_cents=21423))
    e = _delete_refusal(b)
    assert e.data["backend_code"] == "refund_available" and e.data["refund_cents"] == 21423
    assert "$214.23" in e.message and e.data["refund_open_until"]

    b, _ = make_bridge(tmp_path, backend=FakeBackendClient(has_pass=False, checkout_pending=True))
    e = _delete_refusal(b)
    assert e.data["backend_code"] == "payment_in_progress" and "going through" in e.message

    b, _ = make_bridge(tmp_path, backend=FakeBackendClient(has_pass=True))
    assert _delete_refusal(b).data["backend_code"] == "pass_open"


def test_the_backends_delete_refusals_reach_the_app_with_their_fields():
    from app_bridge.backend_http import HttpBackendClient
    body = {"error": {"code": "refund_available", "message": "You can still get a refund of $214.23.",
                      "refund_cents": 21423, "refund_open_until": "2027-01-14T00:00:00+00:00"}}
    client = HttpBackendClient(lambda *a: (409, body), "tok", "acct", "a@example.com")
    with pytest.raises(BackendRefused) as e:
        client.delete_account()
    err = to_bridge_error(e.value)
    assert err.data == {"backend_code": "refund_available", "refund_cents": 21423,
                        "refund_open_until": "2027-01-14T00:00:00+00:00"}
    client = HttpBackendClient(lambda *a: (409, {"error": {"code": "payment_in_progress", "message": "Wait."}}),
                               "tok", "acct", "a@example.com")
    with pytest.raises(BackendRefused) as e:
        client.delete_account()
    assert to_bridge_error(e.value).data == {"backend_code": "payment_in_progress"}


def test_too_many_codes_carries_the_wait_from_the_body_or_the_retry_after_header():
    from app_bridge.backend_http import _with_retry_after, decode
    with pytest.raises(BackendRefused) as e:
        decode(429, {"error": {"code": "too_many_codes", "message": "Wait.", "retry_after_seconds": 120}},
               signed_in=False)
    assert e.value.data == {"retry_after_seconds": 120}
    data = _with_retry_after({"error": {"code": "too_many_codes", "message": "Wait."}}, "90")
    with pytest.raises(BackendRefused) as e:
        decode(429, data, signed_in=False)
    assert e.value.data == {"retry_after_seconds": 90}


def test_wrong_code_replies_keep_tries_left_and_expired():
    from app_bridge.backend_http import decode
    with pytest.raises(BackendRefused) as e:
        decode(401, {"error": {"code": "bad_code", "message": "You have 4 tries left.", "tries_left": 4,
                               "expired": False}}, signed_in=False)
    assert (e.value.code, e.value.data) == ("bad_code", {"tries_left": 4, "expired": False})


def test_the_demo_floors_match_the_backends_current_numbers():
    t = FakeBackendClient().terms()
    assert t.floors_usd_per_hour == {"live": 1.25, "mock": 0.54}

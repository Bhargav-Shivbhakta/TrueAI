"""Stripe return pages, one checkout at a time, and no account deletion while a pass is open."""

import pytest

from backend.config import CHECKOUT_LIFETIME_MINUTES

PAGES = {"/checkout/done": "your pass shows there as soon as the payment is confirmed.",
         "/checkout/cancelled": "No payment was taken. You can close this tab."}


@pytest.mark.parametrize("path,text", PAGES.items())
def test_return_pages_are_plain_text_with_no_account_data(env, path, text):
    r = env.client.get(path)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert text in r.text
    assert "<script" not in r.text.lower() and "http" not in r.text.lower() and "<form" not in r.text.lower()
    assert "set-cookie" not in r.headers


@pytest.mark.parametrize("path", PAGES)
def test_return_pages_need_no_sign_in_and_ignore_query_strings(env, path):
    r = env.client.get(path + "?session_id=cs_test_1&email=a@example.com")
    assert r.status_code == 200 and "cs_test_1" not in r.text and "a@example.com" not in r.text


@pytest.mark.parametrize("path", PAGES)
def test_return_pages_have_strict_security_headers(env, path):
    h = env.client.get(path).headers
    csp = h["content-security-policy"]
    assert "default-src 'none'" in csp and "frame-ancestors 'none'" in csp and "script-src" not in csp.replace(
        "default-src 'none'", "")
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp and "form-action 'none'" in csp
    assert "base-uri 'none'" in csp
    assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY"
    assert h["referrer-policy"] == "no-referrer" and "no-store" in h["cache-control"]
    assert h["cross-origin-opener-policy"] == "same-origin" and h["cross-origin-resource-policy"] == "same-origin"
    assert "camera=()" in h["permissions-policy"]


def test_style_in_the_page_is_allowed_only_by_its_hash(env):
    import base64
    import hashlib
    import re
    r = env.client.get("/checkout/done")
    css = re.search(r"<style>(.*?)</style>", r.text, re.S).group(1)
    digest = base64.b64encode(hashlib.sha256(css.encode()).digest()).decode()
    assert f"style-src 'sha256-{digest}'" in r.headers["content-security-policy"]


def test_pages_are_get_only(env):
    assert env.client.post("/checkout/done").status_code == 405


def test_stripe_is_given_the_pages_built_from_public_base_url(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    c = env.stripe.checkouts[0]
    assert c["success_url"] == env.settings.public_base_url.rstrip("/") + "/checkout/done"
    assert c["cancel_url"] == env.settings.public_base_url.rstrip("/") + "/checkout/cancelled"
    assert 30 <= c["expires_in_minutes"] < CHECKOUT_LIFETIME_MINUTES
    assert "account" not in c["success_url"] and "?" not in c["success_url"]


def _start(env, h):
    v = env.client.get("/v1/passes/terms").json()["version"]
    return env.client.post("/v1/passes/checkout", headers=h, json={"accepted_terms_version": v})


def test_second_checkout_is_refused_while_the_first_can_still_be_paid(env):
    h, _ = env.sign_in()
    assert _start(env, h).status_code == 200
    env.clock.advance(minutes=10)
    r = _start(env, h)
    e = r.json()["error"]
    assert r.status_code == 409 and e["code"] == "checkout_pending"
    assert "25 minutes" in e["message"] and "already" in e["message"]
    assert len(env.stripe.checkouts) == 1


def test_a_new_checkout_is_allowed_once_the_first_has_lapsed(env):
    h, _ = env.sign_in()
    assert _start(env, h).status_code == 200
    env.clock.advance(minutes=CHECKOUT_LIFETIME_MINUTES, seconds=1)
    assert _start(env, h).status_code == 200 and len(env.stripe.checkouts) == 2


def test_second_checkout_is_refused_with_an_active_pass(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    r = _start(env, h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_active"
    assert len(env.stripe.checkouts) == 1


def test_another_account_is_not_blocked_by_a_pending_checkout(env):
    h, _ = env.sign_in("a@example.com")
    _start(env, h)
    h2, _ = env.sign_in("b@example.com")
    assert _start(env, h2).status_code == 200


def test_checkout_allowed_again_after_the_pass_expired(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.clock.advance(days=22)
    assert _start(env, h).status_code == 200


def test_checkout_allowed_again_after_a_refund(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.client.post("/v1/refunds", headers=h)
    assert _start(env, h).status_code == 200


# ---- account deletion ---------------------------------------------------------------------------------------

def test_cannot_delete_the_account_while_a_pass_is_open(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    r = env.client.delete("/v1/account", headers=h)
    e = r.json()["error"]
    assert r.status_code == 409 and e["code"] == "pass_open"
    assert "refund" in e["message"].lower() and "first" in e["message"].lower()
    assert env.client.get("/v1/hours", headers=h).json()["has_pass"] is True      # nothing was deleted


def test_deleting_works_after_the_refund(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    assert env.client.post("/v1/refunds", headers=h).status_code == 200
    assert env.client.delete("/v1/account", headers=h).status_code == 204


def test_deleting_works_once_the_refund_window_has_closed(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.clock.advance(days=28, seconds=1)
    assert env.client.delete("/v1/account", headers=h).status_code == 204


def test_deleting_waits_for_a_pending_checkout_to_lapse(env):
    h, _ = env.sign_in()
    _start(env, h)
    assert env.client.delete("/v1/account", headers=h).json()["error"]["code"] == "payment_in_progress"
    env.clock.advance(minutes=CHECKOUT_LIFETIME_MINUTES + 1)
    assert env.client.delete("/v1/account", headers=h).status_code == 204


def test_expiry_window_edge(env):
    h, _ = env.sign_in()
    env.buy_pass(h)
    env.clock.advance(days=20, hours=23, minutes=59)
    assert env.client.delete("/v1/account", headers=h).status_code == 409
    env.clock.advance(minutes=2)
    r = env.client.delete("/v1/account", headers=h)            # the pass ended; its refund window is still open
    assert r.status_code == 409 and r.json()["error"]["code"] == "refund_available"
    env.clock.advance(days=7)
    assert env.client.delete("/v1/account", headers=h).status_code == 204

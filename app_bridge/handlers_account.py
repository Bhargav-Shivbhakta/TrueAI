"""Sign-in, sign-out, account deletion, checkout and refunds. The token never leaves the engine: these methods
return who is signed in, never the token (accounts.py, session_store.py)."""

from .billing_view import usage_view
from .protocol import BridgeError
from .service import Bridge, require

MAX_EMAIL = 254


def register(b: Bridge) -> None:
    def busy() -> None:
        if b.live is not None or b.mock is not None:
            raise BridgeError("session_active", "A live session or mock interview is running. End it first, then try "
                              "again.")

    def status(_p):
        return b.accounts.status()

    def request_code(p):
        email = require(p, "email")
        if len(email) > MAX_EMAIL:
            raise BridgeError("invalid_input", "That email address is too long. Check it and try again.")
        return b.accounts.request_code(email)

    def verify_code(p):
        return b.accounts.verify_code(require(p, "email"), require(p, "code"))

    def sign_out(_p):
        busy()
        return b.accounts.sign_out()

    def delete_account(_p):
        busy()
        b.accounts.delete_account()
        return {"deleted": True}

    def terms(_p):
        t = b.backend.terms()
        return {"version": t.version, "text": t.text, "price_cents": t.price_cents, "price_usd": t.price_cents / 100,
                "hours": t.hours, "days": t.days, "refund_formula": t.refund_formula,
                "refund_grace_days": t.refund_grace_days, "floors_usd_per_hour": t.floors_usd_per_hour}

    def privacy(_p):
        v = b.backend.privacy()
        return {"version": v.version, "text": v.text}

    def checkout_start(p):
        c = b.backend.start_checkout(require(p, "terms_version"))
        return {"checkout_url": c.url, "checkout_id": c.checkout_id}

    def checkout_status(_p):
        h = b.backend.current_pass()
        return {"active": h.has_pass, "usage": usage_view(h)}

    def refund_request(_p):
        r = b.backend.request_refund()
        return {"paid_usd": r.paid_cents / 100, "ai_cost_usd": round(r.ai_cost_micro_usd / 1_000_000, 2),
                "refund_usd": r.refund_cents / 100, "pass_ended": r.pass_ended}

    b.methods.update({
        "auth.status": status, "auth.request_code": request_code, "auth.verify_code": verify_code,
        "auth.sign_out": sign_out, "account.delete": delete_account, "checkout.terms": terms, "privacy.get": privacy,
        "checkout.start": checkout_start, "checkout.status": checkout_status, "refund.request": refund_request})

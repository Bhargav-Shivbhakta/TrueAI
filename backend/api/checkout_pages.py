"""Where Stripe sends people back to after Checkout. Two fixed pages: no account data, no scripts, no links.
The app does not read them; it polls GET /v1/passes/current to learn whether the payment went through."""

import base64
import hashlib

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter(tags=["checkout"], include_in_schema=False)

_STYLE = ("body{font:18px/1.5 system-ui,sans-serif;max-width:32rem;margin:20vh auto;padding:0 1rem;"
          "color:#111;background:#fff}@media(prefers-color-scheme:dark){body{color:#eee;background:#111}}")
_STYLE_HASH = base64.b64encode(hashlib.sha256(_STYLE.encode("utf-8")).digest()).decode()

HEADERS = {
    "Content-Security-Policy": (f"default-src 'none'; style-src 'sha256-{_STYLE_HASH}'; base-uri 'none'; "
                                "form-action 'none'; frame-ancestors 'none'"),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Strict-Transport-Security": "max-age=31536000",
}


def _page(title: str, text: str) -> HTMLResponse:
    html = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{title}</title>'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><style>{_STYLE}</style></head>'
            f"<body><p>{text}</p></body></html>")
    return HTMLResponse(html, headers=HEADERS)


@router.get("/checkout/done")
def checkout_done():
    # Stripe sends people here for delayed payment methods too, before the money arrives: promise nothing.
    return _page("TrueAI: checkout finished", "Thanks. Go back to TrueAI: your pass shows there as soon as the "
                 "payment is confirmed.")


@router.get("/checkout/cancelled")
def checkout_cancelled():
    return _page("TrueAI: no payment taken", "No payment was taken. You can close this tab.")

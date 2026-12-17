"""All HTTP endpoints. Handlers stay thin; the rules live in backend/services."""

from fastapi import APIRouter, Depends, Request

from ..config import FREE_GIVE_BACK_UNDER_SECONDS
from ..emailer import EmailNotConfigured
from ..errors import ApiError
from ..models import Account
from ..schemas import (
    CheckoutBody,
    FreeMockClaimBody,
    FreeMockFinishBody,
    RequestCodeBody,
    UsageBody,
    VerifyCodeBody,
)
from ..services.passes import terms_payload
from ..services.usage import hours_left
from .deps import Ctx, bearer, current_account, get_ctx

router = APIRouter(prefix="/v1")
LOGIN_RATE_PER_IP_PER_HOUR = 20


def _hours_json(ctx: Ctx, account_id: str) -> dict:
    p = ctx.passes.active_pass(account_id)
    if p is None:
        return {"has_pass": False, "hours_left_seconds": 0, "hours_cap_seconds": 0, "expires_at": None}
    h = hours_left(ctx.db, p)
    return {"has_pass": True, "hours_left_seconds": h.left_seconds, "hours_cap_seconds": h.cap_seconds,
            "expires_at": p.expires_at.isoformat()}



@router.get("/health", tags=["health"])
def health():
    return {"status": "ok"}


# ---- accounts -------------------------------------------------------------------------------------------

@router.post("/auth/request-code", status_code=202)
def request_code(body: RequestCodeBody, request: Request, ctx: Ctx = Depends(get_ctx)):
    ip = request.client.host if request.client else "?"
    if not request.app.state.ip_limiter.allow(ip, LOGIN_RATE_PER_IP_PER_HOUR, 3600):
        raise ApiError(429, "too_many_codes", "Too many codes requested from here. Wait a while, then try again.")
    try:
        ctx.auth.request_code(body.email)
    except EmailNotConfigured as e:
        raise ApiError(503, "email_unavailable", "We can't send sign-in emails right now. Try again later.") from e
    return {"message": "If that address is right, a 6-digit code is on its way. It works for 10 minutes."}


@router.post("/auth/verify-code")
def verify_code(body: VerifyCodeBody, ctx: Ctx = Depends(get_ctx)):
    token, account = ctx.auth.verify_code(body.email, body.code)
    return {"token": token, "account_id": account.id}


@router.post("/auth/sign-out", status_code=204)
def sign_out(request: Request, ctx: Ctx = Depends(get_ctx), _a: Account = Depends(current_account)):
    ctx.auth.sign_out(bearer(request))


@router.delete("/account", status_code=204)
def delete_account(ctx: Ctx = Depends(get_ctx), account: Account = Depends(current_account)):
    ctx.auth.delete_account(account)


# ---- passes ---------------------------------------------------------------------------------------------

@router.get("/passes/terms")
def pass_terms():
    return terms_payload()


@router.post("/passes/checkout")
def checkout(body: CheckoutBody, ctx: Ctx = Depends(get_ctx), account: Account = Depends(current_account)):
    co = ctx.passes.start_checkout(account, body.accepted_terms_version)
    return {"checkout_url": co.url, "checkout_id": co.id}


@router.post("/stripe/webhook")
async def stripe_webhook(request: Request, ctx: Ctx = Depends(get_ctx)):
    payload = await request.body()
    result = ctx.passes.handle_webhook(payload, request.headers.get("stripe-signature", ""))
    return {"result": result}


@router.get("/passes/current")
def current_pass(ctx: Ctx = Depends(get_ctx), account: Account = Depends(current_account)):
    return _hours_json(ctx, account.id)


@router.get("/hours")
def hours(ctx: Ctx = Depends(get_ctx), account: Account = Depends(current_account)):
    return _hours_json(ctx, account.id)


# ---- usage ----------------------------------------------------------------------------------------------

@router.post("/usage")
def report_usage(body: UsageBody, ctx: Ctx = Depends(get_ctx), account: Account = Depends(current_account)):
    p = ctx.passes.latest_pass(account.id)
    rec, is_new = ctx.usage.report(account.id, p, body.session_id, body.kind, body.seconds, body.ai_cost_usd)
    return {"recorded": is_new, "session_id": rec.session_id, **_hours_json(ctx, account.id)}


# ---- free mock ------------------------------------------------------------------------------------------

@router.get("/free-mock")
def free_mock_status(ctx: Ctx = Depends(get_ctx), account: Account = Depends(current_account)):
    return ctx.free_mock.status(account.id)


@router.post("/free-mock/claim")
def free_mock_claim(body: FreeMockClaimBody, ctx: Ctx = Depends(get_ctx), account: Account = Depends(current_account)):
    ctx.free_mock.claim(account.id, body.session_id, body.minutes)
    return {"claimed": True, "minutes": body.minutes}


@router.post("/free-mock/finish")
def free_mock_finish(body: FreeMockFinishBody, ctx: Ctx = Depends(get_ctx),
                     account: Account = Depends(current_account)):
    given_back = ctx.free_mock.finish(account.id, body.session_id, body.seconds_used)
    msg = (f"That was under {FREE_GIVE_BACK_UNDER_SECONDS // 60} minutes, so your free mock interview is back."
           if given_back else "Your free mock interview is used.")
    return {"given_back": given_back, "message": msg}


# ---- refunds --------------------------------------------------------------------------------------------

@router.get("/refunds/quote")
def refund_quote(ctx: Ctx = Depends(get_ctx), account: Account = Depends(current_account)):
    p = ctx.passes.active_pass(account.id)
    if p is None:
        raise ApiError(404, "no_pass", "You don't have an open pass to refund.")
    return ctx.refunds.quote(p)


@router.post("/refunds")
def request_refund(ctx: Ctx = Depends(get_ctx), account: Account = Depends(current_account)):
    return ctx.refunds.request(account.id, ctx.passes.active_pass(account.id))

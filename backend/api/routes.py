"""All HTTP endpoints. Handlers stay thin; the rules live in backend/services."""

from datetime import timedelta

from fastapi import APIRouter, Depends, Query, Request

from ..config import FREE_GIVE_BACK_UNDER_SECONDS
from ..emailer import EmailNotConfigured
from ..errors import ApiError, retry_later
from ..models import Account
from ..schemas import (
    CheckoutBody,
    CredentialsBody,
    FreeMockClaimBody,
    FreeMockFinishBody,
    RefundBody,
    RequestCodeBody,
    UsageBody,
    VerifyCodeBody,
)
from ..services.passes import terms_payload
from ..services.privacy import privacy_payload
from ..services.usage import hours_left, require_hours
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


wellknown = APIRouter()


@wellknown.get("/.well-known/jwks.json")
def jwks(request: Request):
    signer = request.app.state.signer
    if signer is None:
        raise ApiError(404, "not_found", "Not found.")
    return signer.jwks()


@wellknown.get("/.well-known/openid-configuration")
def openid_configuration(request: Request):
    s = request.app.state.settings
    if request.app.state.signer is None or not s.oidc_issuer:
        raise ApiError(404, "not_found", "Not found.")
    return {"issuer": s.oidc_issuer, "jwks_uri": s.oidc_issuer.rstrip("/") + "/.well-known/jwks.json",
            "id_token_signing_alg_values_supported": ["ES256"], "subject_types_supported": ["public"],
            "response_types_supported": ["id_token"]}


@router.get("/health", tags=["health"])
def health():
    return {"status": "ok"}


# ---- accounts -------------------------------------------------------------------------------------------

@router.post("/auth/request-code", status_code=202)
def request_code(body: RequestCodeBody, request: Request, ctx: Ctx = Depends(get_ctx)):
    ip = request.client.host if request.client else "?"
    if not request.app.state.ip_limiter.allow(ip, LOGIN_RATE_PER_IP_PER_HOUR, 3600):
        raise retry_later("too_many_codes", "Too many codes requested from here. Wait a while, then try again.",
                          request.app.state.ip_limiter.retry_after(ip, LOGIN_RATE_PER_IP_PER_HOUR, 3600))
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
    ctx.auth.delete_account(account, lambda: ctx.passes.refuse_deletion_while_money_is_open(account.id, ctx.refunds))


# ---- passes ---------------------------------------------------------------------------------------------

@router.get("/passes/terms")
def pass_terms(ctx: Ctx = Depends(get_ctx)):
    s = ctx.state.settings
    return terms_payload(s.refund_grace_days, s.min_ai_cost_per_hour_usd, s.min_ai_cost_per_hour_mock_usd)


@router.get("/privacy")
def privacy():
    return privacy_payload()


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
    if body.kind == "free_mock" and ctx.state.quota_store.claim_session_id(account.id) != body.session_id:
        # Only the session that holds the free-mock claim may be reported as free: otherwise a modified app
        # could label paid sessions "free_mock" so they never count against the pass or the refund.
        raise ApiError(409, "not_free_mock", "That session isn't your free mock interview, so it can't be "
                       "recorded as free.")
    p = ctx.passes.pass_for_report(account.id, body.session_id)
    if p is not None and body.kind != "free_mock" and (
            p.status != "active"
            or ctx.state.clock() >= p.expires_at + timedelta(seconds=ctx.state.settings.lease_seconds)):
        # No lease can be issued after expiry and the last one lasts lease_seconds: after that no time can be
        # added, so the refund quote is final. A refunded pass is final at once.
        raise ApiError(409, "pass_ended", "Your pass ended, so no more time can be recorded on it.")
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
def refund_quote(pass_id: str | None = Query(default=None, max_length=32, pattern=r"^[A-Za-z0-9]+$"),
                 ctx: Ctx = Depends(get_ctx), account: Account = Depends(current_account)):
    p = ctx.passes.refundable_pass(account.id, pass_id)
    return {**ctx.refunds.quote(p), "pass_id": p.id,
            "refundable_pass_ids": [x.id for x in ctx.passes.refundable_passes(account.id)]}


@router.post("/refunds")
def request_refund(body: RefundBody | None = None, ctx: Ctx = Depends(get_ctx),
                   account: Account = Depends(current_account)):
    p = ctx.passes.refundable_pass(account.id, body.pass_id if body else None)
    return {**ctx.refunds.request(account.id, p), "pass_id": p.id}


# ---- provider credentials -------------------------------------------------------------------------------

@router.post("/session/credentials")
def session_credentials(body: CredentialsBody, request: Request, ctx: Ctx = Depends(get_ctx),
                        account: Account = Depends(current_account)):
    if body.kind == "free_mock":
        max_seconds = ctx.free_mock.seconds_left(account.id, body.session_id, ctx.state.clock())
        pass_id = None
    else:
        p = ctx.passes.active_pass(account.id)
        max_seconds, pass_id = require_hours(ctx.db, p).left_seconds, p.id
    creds, req = ctx.leases.issue(account.id, body.session_id, body.kind, pass_id)
    lease_s = ctx.state.settings.lease_seconds
    expires = req.now + timedelta(seconds=lease_s)
    return {"session_id": body.session_id, "max_seconds": max_seconds, "lease_seconds": lease_s,
            "renew_after_seconds": ctx.state.settings.lease_debit_seconds, "expires_at": expires.isoformat(),
            "credentials": [{"provider": c.provider, "token": c.token, "expires_in_seconds": c.expires_in_seconds,
                             "details": c.details} for c in creds]}

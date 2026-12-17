"""All HTTP endpoints. Handlers stay thin; the rules live in backend/services."""

from fastapi import APIRouter, Depends, Request

from ..emailer import EmailNotConfigured
from ..errors import ApiError
from ..models import Account
from ..schemas import (
    RequestCodeBody,
    VerifyCodeBody,
)
from .deps import Ctx, bearer, current_account, get_ctx

router = APIRouter(prefix="/v1")
LOGIN_RATE_PER_IP_PER_HOUR = 20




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

# TrueAI backend

Accounts, payments and hours only. It never stores audio, transcripts, resumes, prompts or answers.

## Run

```
pip install -e ".[backend]"
export TRUEAI_SECRET_KEY=<32+ random characters>
export TRUEAI_DATABASE_URL=postgresql+pg8000://user:pass@host/db   # SQLite by default
export STRIPE_SECRET_KEY=sk_test_...      # test mode only: live keys are refused
export STRIPE_WEBHOOK_SECRET=whsec_...
alembic -c backend/alembic.ini upgrade head
uvicorn backend.app:app_from_env --factory
```

Email (`TRUEAI_EMAIL_PROVIDER`) and provider-key minting are not wired yet: see `emailer.py` and `credentials.py`.

## Endpoints (all under /v1; errors are `{"error": {"code", "message"}}` in plain language)

| Method and path | What it does |
| --- | --- |
| GET /health | liveness |
| POST /auth/request-code, /auth/verify-code, /auth/sign-out | email one-time code sign-in |
| DELETE /account | delete everything except payment records |
| GET /passes/terms | price, hours, days and the refund formula, shown before payment |
| POST /passes/checkout | start Stripe Checkout (needs the terms version just read) |
| POST /stripe/webhook | signed, idempotent; activates the pass |
| GET /passes/current, /hours | pass and hours left |
| POST /usage | report one finished session (idempotent per session id) |
| GET /free-mock; POST /free-mock/claim, /free-mock/finish | the free 15-minute mock |
| GET /refunds/quote; POST /refunds | refund = paid - AI cost of hours used |
| POST /session/credentials | check pass and hours, return short-lived provider credentials |

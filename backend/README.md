# TrueAI backend

Accounts, payments and hours only. It never stores audio, transcripts, resumes, prompts or answers.

## Run

```
pip install -e ".[backend]"
export TRUEAI_SECRET_KEY=<32+ random characters>
export TRUEAI_DATABASE_URL=postgresql+pg8000://user:pass@host/db   # SQLite by default
export TRUEAI_ELIGIBILITY_KEY=<32+ random bytes, different from TRUEAI_SECRET_KEY>
export TRUEAI_PUBLIC_BASE_URL=https://<where this backend is reached>
export STRIPE_SECRET_KEY=sk_test_...      # test mode only: live keys are refused
export STRIPE_WEBHOOK_SECRET=whsec_...
alembic -c backend/alembic.ini upgrade head
uvicorn backend.app:app_from_env --factory
```

## Environment variables

The server reads the environment as production unless `TRUEAI_ENV=development`. Startup stops with a plain
error if a required setting is wrong.

| Variable | Default | What it does |
| --- | --- | --- |
| `TRUEAI_SECRET_KEY` | required, 32+ characters | pepper for code hashes |
| `TRUEAI_ELIGIBILITY_KEY` | required in production, 32+ bytes, not equal to the secret key | HMAC key for the free-mock eligibility code (below). Keep it outside the database and never rotate it, or everyone becomes eligible again |
| `TRUEAI_PUBLIC_BASE_URL` | required in production: plain `https://` address, no query; dev default `http://localhost:8000` | Stripe returns people to `<base>/checkout/done` and `<base>/checkout/cancelled` |
| `TRUEAI_ENV` | `production` | `development` allows the dev defaults above and derives an eligibility key from the secret key |
| `TRUEAI_REFUND_GRACE_DAYS` | `7` | a refund can be asked for while the pass is open and this many days after it ends |
| `TRUEAI_MIN_AI_COST_PER_HOUR_USD` | `1.25` | refund floor: AI cost counted per hour of live use at least this much |
| `TRUEAI_MIN_AI_COST_PER_HOUR_MOCK_USD` | `0.54` | same for mock interviews |
| `TRUEAI_DATABASE_URL`, `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET` | see above | as before |

The refund rules are stored on each pass when its checkout starts (migration 0006): the terms version the person
accepted, the refund grace days and both floors. Quotes, refunds, the refund window and the account-deletion check use the
pass's own values, so changing these settings only affects passes bought afterwards.

The two floors are capped at the $3.11 live-hour AI cost target (`docs/QUALITY_METRICS.md`). The checkout
return URL variables `TRUEAI_CHECKOUT_SUCCESS_URL` and `TRUEAI_CHECKOUT_CANCEL_URL` are gone: set
`TRUEAI_PUBLIC_BASE_URL` instead.

### Refund floor: where $1.25 and $0.54 come from

`mock_interview/light_hour.py` models a *light, honest* hour from the prices in `mock_interview/pricing.py`
and rounds up to the cent.

| | Live hour | Mock hour |
| --- | --- | --- |
| Speech-to-text | both speakers: 2 x 60 min x $0.0077 = $0.924 | one speaker: $0.462 |
| Voice | not used | on the device: $0 |
| Haiku 5.5 | 120 question checks (150 new input tokens, 10 output each); 12 of them write the 1,500-token cache, the other 108 read it: $0.00627 | 40 follow-ups (400 new, 120 output each); 12 write the 3,000-token cache, 28 read it: $0.00934 |
| Opus 5.5 | 15 answers (800 new input tokens, 250 output each); 6 write the 6,000-token cache, 9 read it: $0.3138 | one debrief (10,000 input, 1,200 output): $0.064 |
| Total | $1.24407, floor **$1.25** (target $3.11) | $0.53534, floor **$0.54** |

A call that writes the cache pays the write price for those tokens and is not also charged a read for them (an
earlier version charged both, which gave $1.25145 and a $1.26 live floor). Passes sold before that change keep
their $1.26 (migration 0006 backfills it); terms version `2026-12-17.3` shows the change.

Per session the refund counts `max(reported cost, speech-to-text floor, hours x floor)`, in proportion for
part hours. A session counts as mock only if every record of it (report and leases) says mock.

### Free-mock eligibility

`free_mock_eligibility(email_key PRIMARY KEY, created_at, in_use, give_backs)` holds HMAC-SHA256 under
`TRUEAI_ELIGIBILITY_KEY` of the email (NFKC, lowercase, trimmed, invisible format characters and quotes around the local part removed,
`+tag` removed, the domain in its xn-- form; for gmail.com/googlemail.com also dots removed and googlemail mapped
to gmail; lookalike letters from other scripts are not folded), the day it was made (midnight UTC, not the moment), whether it is in use
and how often it was given back. No account link, no email. It is written in the same commit as the claim and
kept when the account is deleted. A give-back (under 2 minutes) marks it free and counts on the row, so the one
give-back per person survives account deletion. Accounts that claimed before migration 0005
have no row; deleting such an account lets that person claim once more.

Email (`TRUEAI_EMAIL_PROVIDER`) and provider-key minting are not wired yet: see `emailer.py` and `credentials.py`.

## Endpoints (all under /v1; errors are `{"error": {"code", "message"}}` in plain language)

| Method and path | What it does |
| --- | --- |
| GET /health | liveness |
| POST /auth/request-code, /auth/verify-code, /auth/sign-out | email one-time code sign-in. A wrong code: 401 `bad_code` with `tries_left` and `expired: false`; no live code (never asked, expired, used, or no such account): one identical 401 with `tries_left: 0, expired: true`. Too many codes: 429 with `retry_after_seconds` and a `Retry-After` header |
| DELETE /account | delete everything except payment records and the eligibility code; 409 `pass_open` while a pass is open, 409 `refund_available` (with `refund_cents`, `refund_open_until`) while an ended pass still has a refund above $0 it can ask for, 409 `payment_in_progress` while a checkout is pending (up to 35 minutes) or processing |
| GET /privacy | the privacy text |
| GET /passes/terms | price, hours, days and the refund formula, shown before payment |
| POST /passes/checkout | start Stripe Checkout (needs the terms version just read); 409 while a pass is active or a checkout can still be paid |
| GET /checkout/done, /checkout/cancelled (no /v1) | the two plain pages Stripe returns to; no account data, no scripts |
| POST /stripe/webhook | signed, idempotent; activates the pass |
| GET /passes/current, /hours | pass and hours left |
| POST /usage | report one finished session (idempotent per session id) |
| GET /free-mock; POST /free-mock/claim, /free-mock/finish | the free 15-minute mock |
| GET /refunds/quote; POST /refunds | refund = paid - AI cost of hours used, with the per-kind breakdown; open while the pass is and for 7 days after. The newest pass by default; `?pass_id=` (quote) or `{"pass_id"}` (refund) picks an older one still in its window, listed in `refundable_pass_ids` |
| POST /session/credentials | check pass and hours, return short-lived provider credentials |

"""Settings. Secrets come from environment variables only, never from code or files."""

import hashlib
import hmac
import math
import os
from dataclasses import dataclass
from urllib.parse import urlsplit

from mock_interview.light_hour import LIVE_HOUR_AI_COST_TARGET_USD, light_live_hour_usd, light_mock_hour_usd


class ConfigError(RuntimeError):
    """A required setting is missing. The message says which one and what to do."""


PASS_PRICE_CENTS = 25_000                 # $250
PASS_DAYS = 21                            # three weeks from activation
PASS_HOURS_CAP = 50
PASS_SECONDS_CAP = PASS_HOURS_CAP * 3600
FREE_GIVE_BACK_UNDER_SECONDS = 120        # a free mock that ran under 2 minutes is given back
REFUND_GRACE_DAYS = 7                     # a refund can be asked for while the pass is open and this long after
MAX_REFUND_GRACE_DAYS = 365               # a sanity bound: a huge value overflows date arithmetic at refund time
MIN_AI_COST_PER_HOUR_USD = light_live_hour_usd()        # refund floor per hour of live use ($1.26)
MIN_AI_COST_PER_HOUR_MOCK_USD = light_mock_hour_usd()   # refund floor per hour of mock use ($0.54)
CHECKOUT_LIFETIME_MINUTES = 35            # a Stripe Checkout page stays payable this long; a new one waits for it
STRIPE_CHECKOUT_MINUTES = CHECKOUT_LIFETIME_MINUTES - 2   # Stripe's own expiry (minimum 30): ends before
                                         # the lock, with room for clock skew between us and Stripe
ELIGIBILITY_KEY_MIN_BYTES = 32
MAX_FREE_GIVE_BACKS = 1                   # ...once per account: otherwise claim/finish loops are free AI for ever


@dataclass(frozen=True)
class Settings:
    secret_key: str                       # TRUEAI_SECRET_KEY: pepper for code hashes. Required.
    database_url: str = "sqlite:///./trueai.db"   # TRUEAI_DATABASE_URL: use a postgresql+pg8000:// URL in production
    stripe_secret_key: str = ""           # STRIPE_SECRET_KEY: must be a test-mode key (sk_test_...)
    stripe_webhook_secret: str = ""       # STRIPE_WEBHOOK_SECRET
    public_base_url: str = "http://localhost:8000"   # TRUEAI_PUBLIC_BASE_URL: builds the Stripe return URLs
    production: bool = False              # TRUEAI_ENV=production (the default when reading the environment)
    eligibility_key: str = ""             # TRUEAI_ELIGIBILITY_KEY: 32+ bytes, separate from the secret key (production)
    refund_grace_days: int = REFUND_GRACE_DAYS                        # TRUEAI_REFUND_GRACE_DAYS
    min_ai_cost_per_hour_usd: float = MIN_AI_COST_PER_HOUR_USD        # TRUEAI_MIN_AI_COST_PER_HOUR_USD
    min_ai_cost_per_hour_mock_usd: float = MIN_AI_COST_PER_HOUR_MOCK_USD   # TRUEAI_MIN_AI_COST_PER_HOUR_MOCK_USD
    email_provider: str = ""              # TRUEAI_EMAIL_PROVIDER: empty = sign-in email not set up yet
    max_body_bytes: int = 64 * 1024       # request size limit
    code_ttl_seconds: int = 600           # one-time codes last 10 minutes
    session_days: int = 30
    lease_seconds: int = 300              # a provider-credential lease; the app renews while a session is live
    deepgram_ttl_seconds: int = 60
    max_leases_per_minute: int = 4
    max_leases_per_day: int = 400         # 50 h is 600 five-minute leases over 21 days: far above any honest day
    credential_mode: str = ""             # TRUEAI_CREDENTIAL_MODE: "wif" (Anthropic) or "bedrock"
    deepgram_member_key: str = ""         # DEEPGRAM_MEMBER_KEY: server only, Member role
    oidc_issuer: str = ""                 # TRUEAI_OIDC_ISSUER: the public https issuer URL
    oidc_audience: str = ""               # TRUEAI_OIDC_AUDIENCE: as configured on the Anthropic federation rule
    oidc_signing_key_pem: str = ""        # TRUEAI_OIDC_SIGNING_KEY_PEM: dev only; production signs in KMS
    anthropic_org_id: str = ""            # TRUEAI_ANTHROPIC_ORG_ID
    anthropic_workspaces: str = ""        # TRUEAI_ANTHROPIC_WORKSPACES: "rule_id:workspace_id,rule_id:workspace_id"
    bedrock_role_arn: str = ""            # TRUEAI_BEDROCK_ROLE_ARN

    @property
    def checkout_success_url(self) -> str:
        return self.public_base_url.rstrip("/") + "/checkout/done"

    @property
    def checkout_cancel_url(self) -> str:
        return self.public_base_url.rstrip("/") + "/checkout/cancelled"

    @property
    def eligibility_key_bytes(self) -> bytes:
        """The HMAC key for free-mock eligibility. Production requires its own secret; only a development run
        without one derives a key from the secret key, so local setups need nothing extra."""
        if self.eligibility_key:
            return self.eligibility_key.encode("utf-8")
        if self.production:
            raise ConfigError("Set TRUEAI_ELIGIBILITY_KEY: production never derives it from the secret key.")
        return hmac.new(self.secret_key.encode("utf-8"), b"trueai free-mock eligibility (development only)",
                        hashlib.sha256).digest()

    @property
    def lease_debit_seconds(self) -> int:
        """Pass time each lease debits: the interval the app is told to renew at (a minute before it ends)."""
        return max(1, self.lease_seconds - 60)

    @classmethod
    def from_env(cls, env=None) -> "Settings":
        env = os.environ if env is None else env
        secret = env.get("TRUEAI_SECRET_KEY", "")
        if len(secret) < 32:
            raise ConfigError("Set TRUEAI_SECRET_KEY to a random string of at least 32 characters.")
        kw = {
            "secret_key": secret,
            "stripe_secret_key": env.get("STRIPE_SECRET_KEY", ""),
            "stripe_webhook_secret": env.get("STRIPE_WEBHOOK_SECRET", ""),
            "email_provider": env.get("TRUEAI_EMAIL_PROVIDER", ""),
            "credential_mode": env.get("TRUEAI_CREDENTIAL_MODE", ""),
            "deepgram_member_key": env.get("DEEPGRAM_MEMBER_KEY", ""),
            "oidc_issuer": env.get("TRUEAI_OIDC_ISSUER", ""),
            "oidc_audience": env.get("TRUEAI_OIDC_AUDIENCE", ""),
            "oidc_signing_key_pem": env.get("TRUEAI_OIDC_SIGNING_KEY_PEM", ""),
            "anthropic_org_id": env.get("TRUEAI_ANTHROPIC_ORG_ID", ""),
            "anthropic_workspaces": env.get("TRUEAI_ANTHROPIC_WORKSPACES", ""),
            "bedrock_role_arn": env.get("TRUEAI_BEDROCK_ROLE_ARN", ""),
        }
        mode = env.get("TRUEAI_ENV", "production")
        if mode not in ("production", "development"):
            raise ConfigError("Set TRUEAI_ENV to 'production' or 'development' (it defaults to production).")
        kw["production"] = mode == "production"
        for field, var in (("database_url", "TRUEAI_DATABASE_URL"), ("public_base_url", "TRUEAI_PUBLIC_BASE_URL"),
                           ("eligibility_key", "TRUEAI_ELIGIBILITY_KEY")):
            if env.get(var):
                kw[field] = env[var]
        kw["refund_grace_days"] = _number(env, "TRUEAI_REFUND_GRACE_DAYS", REFUND_GRACE_DAYS, int)
        if kw["refund_grace_days"] > MAX_REFUND_GRACE_DAYS:
            raise ConfigError(f"TRUEAI_REFUND_GRACE_DAYS must be at most {MAX_REFUND_GRACE_DAYS}.")
        kw["min_ai_cost_per_hour_usd"] = _number(env, "TRUEAI_MIN_AI_COST_PER_HOUR_USD",
                                                 MIN_AI_COST_PER_HOUR_USD, float)
        kw["min_ai_cost_per_hour_mock_usd"] = _number(env, "TRUEAI_MIN_AI_COST_PER_HOUR_MOCK_USD",
                                                      MIN_AI_COST_PER_HOUR_MOCK_USD, float)
        for var, v in (("TRUEAI_MIN_AI_COST_PER_HOUR_USD", kw["min_ai_cost_per_hour_usd"]),
                       ("TRUEAI_MIN_AI_COST_PER_HOUR_MOCK_USD", kw["min_ai_cost_per_hour_mock_usd"])):
            if v > LIVE_HOUR_AI_COST_TARGET_USD:
                raise ConfigError(f"{var} is above the ${LIVE_HOUR_AI_COST_TARGET_USD} AI cost target for one "
                                  "live hour. Lower it.")
        if kw["production"]:
            _check_production(kw, secret)
        return cls(**kw)


def _number(env, var: str, default, kind):
    raw = env.get(var)
    if raw in (None, ""):
        return default
    try:
        v = kind(raw)
    except ValueError:
        raise ConfigError(f"{var} must be a number. Got something else.") from None
    if not math.isfinite(v) or v < 0:
        raise ConfigError(f"{var} must be a number that is not negative.")
    return v


def _check_production(kw: dict, secret: str) -> None:
    key = kw.get("eligibility_key", "")
    if len(key.encode("utf-8")) < ELIGIBILITY_KEY_MIN_BYTES:
        raise ConfigError(f"Set TRUEAI_ELIGIBILITY_KEY to a random secret of at least {ELIGIBILITY_KEY_MIN_BYTES} "
                          "bytes. Without it the free mock interview can't be kept from repeating.")
    if key == secret:
        raise ConfigError("TRUEAI_ELIGIBILITY_KEY must be different from TRUEAI_SECRET_KEY.")
    if not _plain_https_url(kw.get("public_base_url", "")):
        raise ConfigError("Set TRUEAI_PUBLIC_BASE_URL to the public https address of this backend, such as "
                          "https://<your API host> (no user name, query or fragment). Stripe sends people back "
                          "there after paying.")


def _plain_https_url(url: str) -> bool:
    """https, a host name, an optional valid port and path; no spaces or control characters, no user info, no
    query or fragment. The return URLs Stripe gets are this plus a fixed path."""
    if not url or any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in url):
        return False
    try:
        u = urlsplit(url)
        port = u.port
    except ValueError:
        return False
    return (u.scheme == "https" and bool(u.hostname) and "@" not in u.netloc and not u.query and not u.fragment
            and "?" not in url and "#" not in url and (port is None or 0 < port < 65536))

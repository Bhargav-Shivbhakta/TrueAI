"""Settings. Secrets come from environment variables only, never from code or files."""

import os
from dataclasses import dataclass


class ConfigError(RuntimeError):
    """A required setting is missing. The message says which one and what to do."""


PASS_PRICE_CENTS = 25_000                 # $250
PASS_DAYS = 21                            # three weeks from activation
PASS_HOURS_CAP = 50
PASS_SECONDS_CAP = PASS_HOURS_CAP * 3600
FREE_GIVE_BACK_UNDER_SECONDS = 120        # a free mock that ran under 2 minutes is given back
MAX_FREE_GIVE_BACKS = 1                   # ...once per account: otherwise claim/finish loops are free AI for ever


@dataclass(frozen=True)
class Settings:
    secret_key: str                       # TRUEAI_SECRET_KEY: pepper for code hashes. Required.
    database_url: str = "sqlite:///./trueai.db"   # TRUEAI_DATABASE_URL: use a postgresql+pg8000:// URL in production
    stripe_secret_key: str = ""           # STRIPE_SECRET_KEY: must be a test-mode key (sk_test_...)
    stripe_webhook_secret: str = ""       # STRIPE_WEBHOOK_SECRET
    checkout_success_url: str = "trueai://checkout/success"
    checkout_cancel_url: str = "trueai://checkout/cancel"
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
        for field, var in (("database_url", "TRUEAI_DATABASE_URL"),
                           ("checkout_success_url", "TRUEAI_CHECKOUT_SUCCESS_URL"),
                           ("checkout_cancel_url", "TRUEAI_CHECKOUT_CANCEL_URL")):
            if env.get(var):
                kw[field] = env[var]
        return cls(**kw)

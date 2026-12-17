"""One free mock interview per person, kept after the account is deleted.

All we keep is a one-way code: HMAC-SHA256 of the normalised email under a secret (TRUEAI_ELIGIBILITY_KEY) that
is not stored in the database. The code has no link to an account and cannot be turned back into the email.
"""

import hashlib
import hmac

GMAIL_DOMAINS = ("gmail.com", "googlemail.com")


def normalize_for_eligibility(email: str) -> str:
    """Lowercase and trim; drop a +tag; at Gmail also drop dots and treat googlemail.com as gmail.com."""
    e = email.strip().lower()
    local, sep, domain = e.rpartition("@")
    if not sep:
        return e
    stripped = local.split("+", 1)[0]
    local = stripped or local              # "+tag@..." has nothing left of the tag: keep it whole
    if domain in GMAIL_DOMAINS:
        domain = "gmail.com"
        local = local.replace(".", "") or local
    return f"{local}@{domain}"


def eligibility_key(secret: bytes, email: str) -> str:
    return hmac.new(secret, normalize_for_eligibility(email).encode("utf-8"), hashlib.sha256).hexdigest()

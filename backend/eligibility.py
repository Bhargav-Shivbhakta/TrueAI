"""One free mock interview per person, kept after the account is deleted.

All we keep is a one-way code: HMAC-SHA256 of the normalised email under a secret (TRUEAI_ELIGIBILITY_KEY) that
is not stored in the database. The code has no link to an account and cannot be turned back into the email.

Normalising folds spellings that reach the same inbox: case, spaces, a +tag, quotes around a plain local part,
full-width and other compatibility forms (NFKC), invisible format characters, a Unicode domain and its xn-- form,
and at Gmail dots and googlemail.com. It does not fold lookalike letters from other scripts: those are different
domains that someone would have to own, and anyone who owns a domain has unlimited addresses anyway.
"""

import hashlib
import hmac
import unicodedata

GMAIL_DOMAINS = ("gmail.com", "googlemail.com")


def _visible(s: str) -> str:
    """NFKC, lowercase, and without format characters such as zero-width spaces (Unicode category Cf)."""
    s = unicodedata.normalize("NFKC", s).lower()
    return "".join(ch for ch in s if unicodedata.category(ch) != "Cf")


def _ascii_domain(domain: str) -> str:
    """The domain as DNS sees it (IDNA 2003 nameprep, then xn-- labels); unchanged if it can't be encoded."""
    try:
        return domain.encode("idna").decode("ascii").lower()
    except UnicodeError:
        return domain


def normalize_for_eligibility(email: str) -> str:
    """Lowercase and trim; drop a +tag; at Gmail also drop dots and treat googlemail.com as gmail.com."""
    e = _visible(email.strip()).strip()
    local, sep, domain = e.rpartition("@")
    if not sep:
        return e
    if len(local) >= 2 and local.startswith('"') and local.endswith('"'):
        local = local[1:-1]
    domain = _ascii_domain(domain.rstrip("."))
    stripped = local.split("+", 1)[0]
    local = stripped or local              # "+tag@..." has nothing left of the tag: keep it whole
    if domain in GMAIL_DOMAINS:
        domain = "gmail.com"
        local = local.replace(".", "") or local
    return f"{local}@{domain}"


def eligibility_key(secret: bytes, email: str) -> str:
    return hmac.new(secret, normalize_for_eligibility(email).encode("utf-8"), hashlib.sha256).hexdigest()

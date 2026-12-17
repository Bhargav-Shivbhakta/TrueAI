"""ALLOWED_HOSTS stays minimal: a host is approved only when our code literally calls it."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import compliance_check as cc


def _literal_hosts(dirs):
    hosts = set()
    for p in cc.iter_files(dirs, {".py", ".ts", ".tsx", ".js", ".rs", ".json", ".toml"}):
        hosts.update(h.lower() for h in cc.URL_RE.findall(p.read_text(encoding="utf-8", errors="replace")))
    return hosts


def test_backend_literal_hosts_are_all_approved():
    assert _literal_hosts(["backend"]) <= cc.ALLOWED_HOSTS


def test_no_unused_stripe_or_issuer_allowance():
    """The stripe SDK holds its own URL; no backend/ code names api.stripe.com, so the gate must not allow it."""
    used = _literal_hosts(cc.SOURCE_DIRS)
    for host in ("api.stripe.com",):
        assert host in used or host not in cc.ALLOWED_HOSTS

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import ai_review
import compliance_check as cc


def _setup(tmp_path, monkeypatch, files: dict):
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    monkeypatch.setattr(cc, "ROOT", tmp_path)


def test_hosts_allow_and_block(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, {
        "copilot_core/ok.py": 'URL = "https://api.anthropic.com/v1/messages"',
        "copilot_core/bad.py": 'URL = "https://evil.example.com/upload"',
    })
    errors = cc.check_hosts()
    assert len(errors) == 1 and "evil.example.com" in errors[0]


def test_banned_claims_and_allow_marker(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, {
        "README.md": "TrueAI is fully undetectable!\nNo stealth here <!-- compliance: allow-claim -->",
        "docs/a.md": "Practice openly.",
    })
    errors = cc.check_claims()
    assert len(errors) == 1 and "undetectable" in errors[0]


def test_consent_gate(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, {
        "live/good.py": "def start_live_session(s):\n    require_consent(s)\n    run()\n\ndef other():\n    pass\n",
        "live/bad.py": "def start_live_session(s):\n    run()\n\ndef require_consent(s):\n    pass\n",
    })
    errors = cc.check_consent_gate()
    assert len(errors) == 1 and "bad.py" in errors[0]


class FakeMeta(dict):
    def get_all(self, key):
        return self.get("_classifiers", [])


def _dist(lic, classifiers=()):
    return SimpleNamespace(metadata=FakeMeta({"License": lic, "_classifiers": list(classifiers)}))


def test_licenses_flag_gpl():
    deps = [("nicepkg", _dist("MIT")), ("gplpkg", _dist("", ["License :: OSI Approved :: GNU General Public "
                                                              "License v3 (GPLv3)"])),
            ("lgplpkg", _dist("LGPL-2.1")), ("missing", None)]
    errors = cc.check_licenses(deps)
    assert len(errors) == 2
    assert "gplpkg" in errors[0] and "not installed" in errors[1]


def test_real_runtime_dependencies_are_allowed():
    names = [n for n, _ in cc.runtime_dependencies()]
    assert "anthropic" in names and "requests" in names
    assert cc.check_licenses() == []


def test_repo_itself_passes_compliance():
    assert cc.check_hosts() == [] and cc.check_claims() == [] and cc.check_consent_gate() == []


def test_every_shipped_package_is_scanned():
    """Every package the wheel ships must be in the gate's SOURCE_DIRS."""
    import tomllib

    pyproject = tomllib.loads((cc.ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    include = pyproject["tool"]["setuptools"]["packages"]["find"]["include"]
    shipped = {pattern.rstrip("*").rstrip(".") for pattern in include}
    assert shipped <= set(cc.SOURCE_DIRS), shipped - set(cc.SOURCE_DIRS)

class FakeClient:
    def __init__(self, reply):
        self.messages = SimpleNamespace(create=lambda **kw: SimpleNamespace(
            content=[SimpleNamespace(type="text", text=reply)]))


def test_ai_review_parses_and_renders():
    reply = 'Here: {"summary": "One bug", "findings": [{"severity": "blocking", "file": "a.py", "line": 3,' \
            ' "issue": "crash", "fix": "guard None"}]}'
    result = ai_review.review("verifier", "diff --git a/a.py", client=FakeClient(reply))
    md = ai_review.to_markdown("verifier", result)
    assert "BLOCKING" in md and "a.py:3" in md


def test_ai_review_skips_without_key(monkeypatch, capsys):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert ai_review.main(["--role", "security"]) == 0
    assert "SKIP" in capsys.readouterr().out

"""The gate scans our code, not build output or vendored dependencies."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import compliance_check as cc

SKIPPED = [
    "app/node_modules/pkg/index.js",
    "app/dist/bundle.js",
    "app/src-tauri/target/debug/build/x.rs",
    "app/src-tauri/gen/schemas/y.json",
    "app/__pycache__/z.py",
    "app/.venv/lib/site.py",
    "backend/node_modules/pkg/index.js",
    "mock_interview/dist/w.js",
    "app/nested/src-tauri/target/q.rs",
]

BAD_URL = 'const u = "https://evil.example.com/x";\n'


def _plant(tmp_path, monkeypatch, rel, text):
    p = tmp_path / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    monkeypatch.setattr(cc, "ROOT", tmp_path)


@pytest.mark.parametrize("rel", SKIPPED)
def test_hosts_skip_build_output_and_vendored_deps(tmp_path, monkeypatch, rel):
    _plant(tmp_path, monkeypatch, rel, BAD_URL)
    assert cc.check_hosts() == []


@pytest.mark.parametrize("rel", SKIPPED)
def test_claims_skip_build_output_and_vendored_deps(tmp_path, monkeypatch, rel):
    _plant(tmp_path, monkeypatch, rel.rsplit(".", 1)[0] + ".js", "// this is undetectable\n")
    assert cc.check_claims() == []


@pytest.mark.parametrize("rel", SKIPPED)
def test_capture_flags_skip_build_output_and_vendored_deps(tmp_path, monkeypatch, rel):
    _plant(tmp_path, monkeypatch, rel, "window.set_content_protected(true)\n")
    assert cc.check_capture_flags() == []


def test_our_own_code_next_to_skipped_dirs_is_still_scanned(tmp_path, monkeypatch):
    _plant(tmp_path, monkeypatch, "app/src/main.ts", BAD_URL)
    _plant(tmp_path, monkeypatch, "app/src-tauri/src/main.rs", "window.set_content_protected(true)\n")
    assert len(cc.check_hosts()) == 1
    assert len(cc.check_capture_flags()) == 1


def test_app_bridge_is_scanned(tmp_path, monkeypatch):
    _plant(tmp_path, monkeypatch, "app_bridge/sidecar.py", 'URL = "https://evil.example.com/x"\n')
    assert "app_bridge" in cc.SOURCE_DIRS
    assert len(cc.check_hosts()) == 1


def test_all_source_dirs_we_ship_or_plan_are_listed():
    assert {"mock_interview", "app", "backend", "app_bridge"} <= set(cc.SOURCE_DIRS)

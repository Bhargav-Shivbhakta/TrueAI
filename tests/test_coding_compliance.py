"""The app is visible by design: code that hides our window from capture or sharing must fail the gate."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import compliance_check as cc

PLANTED = {
    "windows api": "ctypes.windll.user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)",
    "monitor affinity": "SetWindowDisplayAffinity(hwnd, 1)",
    "tauri rust": "window.set_content_protected(true)?;",
    "tauri js": "await appWindow.setContentProtected(true)",
    "tauri config": '"contentProtected": true,',
    "electron": "win.setContentProtection(true)",
    "macos": "window.sharingType = NSWindowSharingNone",
    "plain flag": "exclude_from_capture = True",
    "kebab flag": "exclude-from-screen-capture: on",
    "share flag": "excludeFromScreenShare = true",
    "layered overlay": "style |= WS_EX_LAYERED | WS_EX_TRANSPARENT",
    "click through": "window.set_ignore_cursor_events(true)",
    "transparent window json": '"transparent": true,',
    "transparent js": "new BrowserWindow({ transparent: true })",
}


@pytest.mark.parametrize("name,line", PLANTED.items())
def test_each_pattern_catches_its_flag(name, line):
    assert cc.BANNED_CAPTURE_FLAGS.search(line), name


@pytest.mark.parametrize("suffix,dirname", [(".py", "live"), (".rs", "src-tauri"), (".json", "src-tauri"),
                                            (".ts", "src")])
def test_gate_fails_on_planted_flag(tmp_path, monkeypatch, suffix, dirname):
    d = tmp_path / dirname
    d.mkdir()
    (d / f"window{suffix}").write_text("fn x() {}\n" + PLANTED["tauri rust"] + "\n", encoding="utf-8")
    monkeypatch.setattr(cc, "ROOT", tmp_path)
    errors = cc.check_capture_flags()
    assert len(errors) == 1 and "hides the window" in errors[0] and f"window{suffix}:2" in errors[0].replace("\\", "/")


def test_gate_passes_clean_code_and_honours_allow_marker(tmp_path, monkeypatch):
    d = tmp_path / "live"
    d.mkdir()
    (d / "ok.py").write_text("window.show()\nimage = transparent_background(False)\n", encoding="utf-8")
    (d / "doc.py").write_text(f"# banned: SetWindowDisplayAffinity  # {cc.CLAIM_ALLOW_MARKER}\n", encoding="utf-8")
    monkeypatch.setattr(cc, "ROOT", tmp_path)
    assert cc.check_capture_flags() == []


def test_gate_is_part_of_the_run():
    src = Path(cc.__file__).read_text(encoding="utf-8")
    assert '"capture flags": check_capture_flags' in src


def test_our_own_code_has_no_capture_hiding_flags():
    """Real tree: nothing in the shipped code may hide the window from capture or sharing."""
    assert cc.check_capture_flags() == []

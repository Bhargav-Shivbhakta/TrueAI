"""The app is visible by design: code that hides our window from capture or sharing must fail the gate."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import compliance_check as cc

PLANTED = {
    "windows api": "ctypes.windll.user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)",
    "monitor affinity": "SetWindowDisplayAffinity(hwnd, 1)",
    "windows-rs": "unsafe { SetWindowDisplayAffinity(HWND(h), WINDOW_DISPLAY_AFFINITY(0x11)) }",
    "exclude constant alone": "AFFINITY = WDA_EXCLUDEFROMCAPTURE",
    "tauri rust": "window.set_content_protected(true)?;",
    "tauri builder": "WebviewWindowBuilder::new(app, \"main\", url).content_protected(true)",
    "tauri js": "await appWindow.setContentProtected(true)",
    "tauri config": '"contentProtected": true,',
    "tauri capability": '"core:window:allow-set-content-protected",',
    "electron": "win.setContentProtection(true)",
    "macos objc": "[window setSharingType:NSWindowSharingNone];",
    "macos swift": "window.sharingType = .none",
    "macos pyobjc": "ns_window.setSharingType_(0)",
    "macos objc2": "ns_window.setSharingType(NSWindowSharingType::None);",
    "macos constant": "window.sharingType = NSWindowSharingNone",
    "plain flag": "exclude_from_capture = True",
    "kebab flag": "exclude-from-screen-capture: on",
    "share flag": "excludeFromScreenShare = true",
    "click through win32": "style |= WS_EX_LAYERED | WS_EX_TRANSPARENT",
    "click through tauri": "window.set_ignore_cursor_events(true)",
    "click through tauri js": "await appWindow.setIgnoreCursorEvents(true)",
    "click through electron": "win.setIgnoreMouseEvents(true, { forward: true })",
}

# Ordinary desktop-app code that must keep passing (it does not hide anything from capture).
LEGIT = {
    "transparent tauri window": '"transparent": true,',
    "transparent electron window": "new BrowserWindow({ transparent: true, frame: false })",
    "three.js material": "new MeshBasicMaterial({ transparent: true, opacity: 0.5 })",
    "layered window for fade": "ex_style |= WS_EX_LAYERED",
    "panel that does not steal focus": "ex_style |= WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW",
    "read sharing state": "if window.sharingType == .none { warn() }",
    "cg window info": "if info[kCGWindowSharingState] == kCGWindowSharingNone: continue",
    "spaces behaviour": "panel.collectionBehavior = [.canJoinAllSpaces, .transient]",
    "always on top": "window.set_always_on_top(true)",
}


@pytest.mark.parametrize("name,line", LEGIT.items())
def test_legitimate_ui_code_is_not_blocked(name, line):
    assert not cc.BANNED_CAPTURE_FLAGS.search(line), name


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
    (d / "doc.py").write_text(f"# banned: SetWindowDisplayAffinity  # {cc.CAPTURE_ALLOW_MARKER}\n", encoding="utf-8")
    (d / "doc.rs").write_text(f"    // never call set_content_protected  {cc.CAPTURE_ALLOW_MARKER}\n", encoding="utf-8")
    monkeypatch.setattr(cc, "ROOT", tmp_path)
    assert cc.check_capture_flags() == []


def test_allow_marker_never_exempts_code(tmp_path, monkeypatch):
    d = tmp_path / "src-tauri"
    d.mkdir()
    (d / "main.rs").write_text(f"window.set_content_protected(true)?; // {cc.CAPTURE_ALLOW_MARKER}\n"
                               f"win.setContentProtection(true) # {cc.CLAIM_ALLOW_MARKER}\n", encoding="utf-8")
    monkeypatch.setattr(cc, "ROOT", tmp_path)
    assert len(cc.check_capture_flags()) == 2


def test_build_output_and_generated_schemas_are_skipped_but_capabilities_are_not(tmp_path, monkeypatch):
    line = '"core:window:allow-set-content-protected",\n'
    for rel in ("src-tauri/gen/schemas/desktop-schema.json", "src-tauri/target/debug/build/out.rs",
                "src/node_modules/@tauri-apps/api/window.js", "src-tauri/capabilities/default.json"):
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(line, encoding="utf-8")
    monkeypatch.setattr(cc, "ROOT", tmp_path)
    errors = cc.check_capture_flags()
    assert len(errors) == 1 and "capabilities" in errors[0]


def test_gate_is_part_of_the_run():
    src = Path(cc.__file__).read_text(encoding="utf-8")
    assert '"capture flags": check_capture_flags' in src


def test_our_own_code_has_no_capture_hiding_flags():
    """Real tree: nothing in the shipped code may hide the window from capture or sharing."""
    assert cc.check_capture_flags() == []

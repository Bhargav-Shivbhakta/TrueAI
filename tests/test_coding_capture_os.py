"""The OS backend's pure parts, with fake mss and Quartz modules. The ctypes (Windows) and real Quartz calls
are checked by hand on Windows and macOS; see the module docstring of live/capture_os.py."""

import sys
import types
from typing import ClassVar

import pytest

from live import capture_os
from live.capture import CaptureError, WindowRef

# Two monitors: a 1920x1080 secondary to the LEFT of the 2560x1440 primary, so the desktop starts at x=-1920.
DESKTOP = {"left": -1920, "top": 0, "width": 1920 + 2560, "height": 1440}


def test_clip_keeps_windows_on_a_monitor_with_negative_coordinates():
    assert capture_os.clip_to_desktop((-1800, 100, -200, 900), DESKTOP) == \
        {"left": -1800, "top": 100, "width": 1600, "height": 800}


def test_clip_trims_parts_hanging_off_the_desktop():
    assert capture_os.clip_to_desktop((-2000, -50, -1000, 500), DESKTOP) == \
        {"left": -1920, "top": 0, "width": 920, "height": 500}
    assert capture_os.clip_to_desktop((2000, 1000, 3000, 2000), DESKTOP) == \
        {"left": 2000, "top": 1000, "width": 560, "height": 440}


@pytest.mark.parametrize("rect", [(-32000, -32000, -31840, -31972),  # Windows parks minimized windows here
                                  (5000, 0, 6000, 800), (0, 0, 40, 40)])
def test_minimized_off_screen_and_tiny_windows_are_refused(rect):
    with pytest.raises(CaptureError, match="off screen or minimized"):
        capture_os.clip_to_desktop(rect, DESKTOP)


class _FakeMss:
    grabs: ClassVar[list] = []

    def __init__(self):
        self.monitors = [DESKTOP, {"left": 0, "top": 0, "width": 2560, "height": 1440}]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def grab(self, region):
        _FakeMss.grabs.append(region)
        return types.SimpleNamespace(rgb=b"\x00" * (region["width"] * region["height"] * 3),
                                     size=(region["width"], region["height"]))


@pytest.fixture
def fake_mss(monkeypatch):
    mod = types.ModuleType("mss")
    mod.mss = _FakeMss
    tools = types.ModuleType("mss.tools")
    tools.to_png = lambda rgb, size: b"PNG" + bytes(str(size), "ascii")
    mod.tools = tools
    monkeypatch.setitem(sys.modules, "mss", mod)
    monkeypatch.setitem(sys.modules, "mss.tools", tools)
    _FakeMss.grabs = []
    return _FakeMss


def test_backend_grabs_only_the_fresh_window_rectangle(fake_mss):
    rects = iter([(-1800, 100, -200, 900), (-1700, 200, -100, 1000)])  # the window moved between list and grab
    be = capture_os.MssBackend(lister=lambda: [WindowRef(7, "LeetCode", "chrome", next(rects))])
    be.list_windows()
    be.capture_window(7)
    assert fake_mss.grabs == [{"left": -1700, "top": 200, "width": 1600, "height": 800}]


def test_backend_closed_window_and_whole_screen(fake_mss):
    be = capture_os.MssBackend(lister=lambda: [])
    with pytest.raises(CaptureError, match="closed or minimized"):
        be.capture_window(7)
    assert fake_mss.grabs == []
    be.capture_screen()
    assert fake_mss.grabs == [{"left": 0, "top": 0, "width": 2560, "height": 1440}]


def _quartz(windows, permitted=True):
    q = types.SimpleNamespace(kCGWindowListOptionOnScreenOnly=1, kCGWindowListExcludeDesktopElements=16,
                              kCGNullWindowID=0, CGWindowListCopyWindowInfo=lambda opts, wid: windows)
    q.CGPreflightScreenCaptureAccess = lambda: permitted
    return q


def _win(num, name, owner, layer=0, alpha=1.0, pid=111, bounds=None):
    return {"kCGWindowNumber": num, "kCGWindowName": name, "kCGWindowOwnerName": owner, "kCGWindowLayer": layer,
            "kCGWindowAlpha": alpha, "kCGWindowOwnerPID": pid,
            "kCGWindowBounds": bounds or {"X": -1440, "Y": -200, "Width": 1200, "Height": 800}}


def test_mac_list_skips_system_layers_invisible_and_own_windows():
    import os
    q = _quartz([_win(1, "Two Sum - LeetCode", "Google Chrome"),
                 _win(2, "Menubar", "Window Server", layer=25),
                 _win(3, "Invisible overlay", "Someone", alpha=0),
                 _win(4, "TrueAI", "Python", pid=os.getpid())])
    out = capture_os._mac_windows(q)
    assert [w.id for w in out] == [1]
    assert out[0].rect == (-1440, -200, -240, 600)  # points, negative offsets kept (display left/above main)


def test_mac_without_screen_recording_permission_says_how_to_fix_it():
    with pytest.raises(CaptureError, match="Screen Recording"):
        capture_os._mac_windows(_quartz([_win(1, "x", "y")], permitted=False))
    q = _quartz([_win(1, "", "Google Chrome"), _win(2, "", "zoom.us")])
    del q.CGPreflightScreenCaptureAccess          # older macOS: infer it from every title being empty
    with pytest.raises(CaptureError, match="Screen Recording"):
        capture_os._mac_windows(q)


def test_linux_is_refused_plainly(monkeypatch):
    monkeypatch.setattr(capture_os.sys, "platform", "linux")
    with pytest.raises(CaptureError, match="Windows and macOS only"):
        capture_os.MssBackend().list_windows()

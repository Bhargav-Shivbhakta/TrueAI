"""Real capture backends (optional `capture` extra). Tested by hand on Windows and macOS, not in CI.

How it works: mss (MIT) grabs screen pixels; for one window we grab that window's rectangle and
crop to it. This is not true per-window capture: whatever is drawn on top of the window (another
app, our own panel) is in the picture too, and a minimized window cannot be captured. That is the
honest trade-off: native per-window APIs are deprecated (macOS CGWindowListCreateImage) or need
heavier dependencies. Window lists come from ctypes on Windows and Quartz (pyobjc, MIT) on macOS.

macOS: window titles and capture need the Screen Recording permission (System Settings > Privacy &
Security > Screen & System Audio Recording). Without it titles come back empty and we say so.
Linux is not supported yet.
"""

import sys

from .capture import CaptureError, WindowRef


def _png(shot) -> bytes:
    import mss.tools
    return mss.tools.to_png(shot.rgb, shot.size)


class MssBackend:
    def __init__(self, lister=None):
        self._lister = lister or _os_lister()

    def list_windows(self) -> list[WindowRef]:
        return self._lister()

    def capture_screen(self) -> bytes:
        import mss
        with mss.mss() as sct:
            return _png(sct.grab(sct.monitors[1]))

    def capture_window(self, window_id) -> bytes:
        import mss
        win = next((w for w in self._lister() if w.id == window_id), None)
        if win is None:
            raise CaptureError("That window is closed or minimized. Open it and try again.")
        left, top, right, bottom = win.rect
        with mss.mss() as sct:
            screen = sct.monitors[0]  # the whole virtual desktop
            left, top = max(left, screen["left"]), max(top, screen["top"])
            right, bottom = min(right, screen["left"] + screen["width"]), min(bottom, screen["top"] + screen["height"])
            if right - left < 50 or bottom - top < 50:
                raise CaptureError("That window is off screen or minimized. Bring it back and try again.")
            return _png(sct.grab({"left": left, "top": top, "width": right - left, "height": bottom - top}))


def _os_lister():
    if sys.platform == "win32":
        return _windows_windows
    if sys.platform == "darwin":
        return _mac_windows

    def unsupported():
        raise CaptureError("Window capture works on Windows and macOS only for now.")
    return unsupported


def _windows_windows() -> list[WindowRef]:
    import ctypes
    from ctypes import wintypes
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    out: list[WindowRef] = []

    def process_name(hwnd) -> str:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        handle = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(len(buf))
            ok = kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
            return buf.value.rsplit("\\", 1)[-1] if ok else ""
        finally:
            kernel32.CloseHandle(handle)

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n == 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        r = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        out.append(WindowRef(int(hwnd), buf.value, process_name(hwnd), (r.left, r.top, r.right, r.bottom)))
        return True

    user32.SetProcessDPIAware()  # rectangles in real pixels, matching what mss grabs
    user32.EnumWindows(visit, 0)
    return out


def _mac_windows() -> list[WindowRef]:
    import Quartz
    opts = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    out = []
    for w in Quartz.CGWindowListCopyWindowInfo(opts, Quartz.kCGNullWindowID) or []:
        if w.get("kCGWindowLayer", 1) != 0:
            continue  # menu bar, dock, overlays
        b = w.get("kCGWindowBounds", {})
        x, y = int(b.get("X", 0)), int(b.get("Y", 0))
        rect = (x, y, x + int(b.get("Width", 0)), y + int(b.get("Height", 0)))
        out.append(WindowRef(int(w["kCGWindowNumber"]), w.get("kCGWindowName", "") or "",
                             w.get("kCGWindowOwnerName", "") or "", rect))
    return out

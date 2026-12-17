"""Real capture backends (optional `capture` extra). Tested by hand on Windows and macOS, not in CI.

How it works: mss (MIT) grabs screen pixels; for one window we grab that window's rectangle and
crop to it. This is not true per-window capture: whatever is drawn on top of the window (another
app, our own panel) is in the picture too, and a minimized window cannot be captured. That is the
honest trade-off: native per-window APIs are deprecated (macOS CGWindowListCreateImage) or need
heavier dependencies. Window lists come from ctypes on Windows and Quartz (pyobjc, MIT) on macOS.

Coordinates must match what mss grabs:
- Windows: the process is made per-monitor DPI aware *before* the first window rectangle is read or
  mss is used, so GetWindowRect/DWM bounds and mss both work in physical pixels on every monitor
  (a system-DPI-aware process gets scaled rectangles on a monitor with a different scale).
- macOS: Quartz window bounds and mss both use global display points (origin top-left of the main
  display; displays left of or above it have negative coordinates). mss returns the Retina pixels.

macOS: window titles and capture need the Screen Recording permission (System Settings > Privacy &
Security > Screen & System Audio Recording). Without it we say so instead of returning a blank list.
Linux is not supported yet.
"""

import os
import sys

from .capture import CaptureError, WindowRef

MIN_SIDE = 50  # px; anything smaller is off screen or a sliver


def _png(shot) -> bytes:
    import mss.tools
    return mss.tools.to_png(shot.rgb, shot.size)


def clip_to_desktop(rect: tuple[int, int, int, int], desktop: dict) -> dict:
    """The part of `rect` (left, top, right, bottom) that lies on the virtual desktop, as an mss region.

    `desktop` is mss monitors[0], which can start at negative coordinates on multi-monitor setups.
    """
    left, top, right, bottom = rect
    left, top = max(left, desktop["left"]), max(top, desktop["top"])
    right = min(right, desktop["left"] + desktop["width"])
    bottom = min(bottom, desktop["top"] + desktop["height"])
    if right - left < MIN_SIDE or bottom - top < MIN_SIDE:
        raise CaptureError("That window is off screen or minimized. Bring it back and try again.")
    return {"left": left, "top": top, "width": right - left, "height": bottom - top}


class MssBackend:
    def __init__(self, lister=None):
        if lister is None and sys.platform == "win32":
            _win_dpi_aware()  # before any rectangle is read and before mss starts
        self._lister = lister or _os_lister()

    def list_windows(self) -> list[WindowRef]:
        return self._lister()

    def capture_screen(self) -> bytes:
        import mss
        with mss.mss() as sct:
            return _png(sct.grab(sct.monitors[1]))  # the primary display

    def capture_window(self, window_id) -> bytes:
        import mss
        win = next((w for w in self._lister() if w.id == window_id), None)  # fresh rectangle every time
        if win is None:
            raise CaptureError("That window is closed or minimized. Open it and try again.")
        with mss.mss() as sct:
            return _png(sct.grab(clip_to_desktop(win.rect, sct.monitors[0])))


def _os_lister():
    if sys.platform == "win32":
        return _windows_windows
    if sys.platform == "darwin":
        return _mac_windows

    def unsupported():
        raise CaptureError("Window capture works on Windows and macOS only for now.")
    return unsupported


# ---------------- Windows ----------------
_DPI_DONE = False


def _win_dpi_aware() -> None:
    """Per-monitor v2 if available (Win10 1703+), else per-monitor (8.1), else system aware (Vista)."""
    global _DPI_DONE
    if _DPI_DONE:
        return
    import ctypes
    _DPI_DONE = True
    try:
        user32 = ctypes.WinDLL("user32")
        fn = user32.SetProcessDpiAwarenessContext
        fn.argtypes, fn.restype = [ctypes.c_void_p], ctypes.c_int
        if fn(ctypes.c_void_p(-4)):  # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
            return
    except (AttributeError, OSError):
        pass
    try:
        if ctypes.WinDLL("shcore").SetProcessDpiAwareness(2) == 0:  # PROCESS_PER_MONITOR_DPI_AWARE
            return
    except (AttributeError, OSError):
        pass
    ctypes.WinDLL("user32").SetProcessDPIAware()  # already-set awareness makes this a harmless no-op


def _win_api():
    """Private DLL handles with argtypes/restype, so 64-bit handles are never truncated to C int."""
    import ctypes
    from ctypes import wintypes as w
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    dwmapi = ctypes.WinDLL("dwmapi")
    enum_proc = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    sigs = {
        (user32, "EnumWindows"): ([enum_proc, w.LPARAM], w.BOOL),
        (user32, "IsWindowVisible"): ([w.HWND], w.BOOL),
        (user32, "IsIconic"): ([w.HWND], w.BOOL),
        (user32, "GetWindowTextLengthW"): ([w.HWND], ctypes.c_int),
        (user32, "GetWindowTextW"): ([w.HWND, w.LPWSTR, ctypes.c_int], ctypes.c_int),
        (user32, "GetWindowRect"): ([w.HWND, ctypes.POINTER(w.RECT)], w.BOOL),
        (user32, "GetWindowThreadProcessId"): ([w.HWND, ctypes.POINTER(w.DWORD)], w.DWORD),
        (kernel32, "OpenProcess"): ([w.DWORD, w.BOOL, w.DWORD], w.HANDLE),
        (kernel32, "QueryFullProcessImageNameW"): ([w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)], w.BOOL),
        (kernel32, "CloseHandle"): ([w.HANDLE], w.BOOL),
        (dwmapi, "DwmGetWindowAttribute"): ([w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD], ctypes.c_long),
    }
    for (dll, name), (args, res) in sigs.items():
        fn = getattr(dll, name)
        fn.argtypes, fn.restype = args, res
    return ctypes, w, user32, kernel32, dwmapi, enum_proc


def _windows_windows() -> list[WindowRef]:
    _win_dpi_aware()
    ctypes, w, user32, kernel32, dwmapi, enum_proc = _win_api()
    own_pid = os.getpid()
    out: list[WindowRef] = []

    def process_name(pid: int) -> str:
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = w.DWORD(len(buf))
            ok = kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
            return buf.value.rsplit("\\", 1)[-1] if ok else ""
        finally:
            kernel32.CloseHandle(handle)

    def cloaked(hwnd) -> bool:
        """On another virtual desktop or a suspended UWP app: 'visible' but not on screen."""
        val = w.DWORD()
        hr = dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(val), ctypes.sizeof(val))  # DWMWA_CLOAKED
        return hr == 0 and val.value != 0

    def bounds(hwnd) -> tuple[int, int, int, int]:
        """The visible frame (DWMWA_EXTENDED_FRAME_BOUNDS) without the invisible resize border."""
        r = w.RECT()
        if dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:
            user32.GetWindowRect(hwnd, ctypes.byref(r))
        return r.left, r.top, r.right, r.bottom

    def visit(hwnd, _lparam):
        if not hwnd or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd) or cloaked(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return True
        pid = w.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == own_pid:
            return True  # our own window is never a capture target
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        out.append(WindowRef(int(hwnd), buf.value, process_name(pid.value), bounds(hwnd)))
        return True

    callback = enum_proc(visit)  # keep a reference for the duration of the call
    user32.EnumWindows(callback, 0)
    return out


# ---------------- macOS ----------------
SCREEN_PERMISSION = ("TrueAI needs the Screen Recording permission to see window names. Turn it on in System "
                     "Settings > Privacy & Security > Screen & System Audio Recording, then reopen TrueAI.")


def _mac_windows(quartz=None) -> list[WindowRef]:
    q = quartz
    if q is None:
        import Quartz as q
    preflight = getattr(q, "CGPreflightScreenCaptureAccess", None)  # macOS 10.15+
    if preflight is not None and not preflight():
        raise CaptureError(SCREEN_PERMISSION)
    opts = q.kCGWindowListOptionOnScreenOnly | q.kCGWindowListExcludeDesktopElements
    own_pid = os.getpid()
    out, untitled = [], 0
    for info in q.CGWindowListCopyWindowInfo(opts, q.kCGNullWindowID) or []:
        if info.get("kCGWindowLayer", 1) != 0 or info.get("kCGWindowAlpha", 1) == 0:
            continue  # menu bar, dock, overlays, fully transparent windows
        if info.get("kCGWindowOwnerPID") == own_pid:
            continue  # our own window is never a capture target
        b = info.get("kCGWindowBounds", {})
        x, y = int(b.get("X", 0)), int(b.get("Y", 0))
        rect = (x, y, x + int(b.get("Width", 0)), y + int(b.get("Height", 0)))
        title = info.get("kCGWindowName", "") or ""
        untitled += not title
        out.append(WindowRef(int(info["kCGWindowNumber"]), title, info.get("kCGWindowOwnerName", "") or "", rect))
    if out and untitled == len(out):
        raise CaptureError(SCREEN_PERMISSION)  # no titles at all: the permission is missing
    return out

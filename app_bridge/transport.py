"""How requests reach the Bridge: stdin/stdout for the app, an optional localhost WebSocket for development.

Why stdin/stdout: the sidecar is a child of the app, so the pipe is private to the two processes. There is no port
for another program on the machine (or a web page, through the browser) to find, and no token to leak. A localhost
WebSocket needs a port, a per-launch secret and an origin check; --dev-ws exists only so the screens can be built
and screenshotted in a browser, and it is never started by the app.
"""

import asyncio
import json
import secrets
import sys
import threading
from typing import TextIO

from . import protocol
from .service import Bridge


class StdioTransport:
    def __init__(self, stdin: TextIO | None = None, stdout: TextIO | None = None):
        self.stdin = stdin or sys.stdin
        self.stdout = stdout or sys.stdout
        self._lock = threading.Lock()

    def write(self, line: str) -> None:
        with self._lock:
            self.stdout.write(line + "\n")
            self.stdout.flush()

    def emit(self, name: str, data: dict) -> None:
        self.write(protocol.event(name, data))

    def serve(self, bridge: Bridge) -> None:
        """Read requests until stdin closes (the app quit), then shut the bridge down. A line is read at most
        MAX_LINE_BYTES at a time: a longer one is refused and skipped, never held in memory whole."""
        limit = protocol.MAX_LINE_BYTES
        try:
            while True:
                line = self.stdin.readline(limit + 1)
                if not line:
                    break
                if len(line) > limit and not line.endswith("\n"):
                    while line and not line.endswith("\n"):   # drop the rest of it
                        line = self.stdin.readline(limit + 1)
                    self.write(protocol.fail(None, protocol.BridgeError(
                        "too_large", "That file is too large to send. Pick a smaller one.")))
                    continue
                if line.strip():
                    bridge.handle_line(line, self.write)
        finally:
            bridge.shutdown()


def origin_ok(origin: str) -> bool:
    """A page served from this computer (the Vite dev server), or no browser at all. Compared exactly: a
    prefix check would let a look-alike host (127.0.0.1 followed by .attacker.example) through."""
    if origin == "":
        return True
    from urllib.parse import urlparse
    try:
        u = urlparse(origin)
        return u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost") and u.path in ("", "/")
    except ValueError:
        return False


def serve_dev_websocket(make_bridge, port: int = 8765, token: str | None = None) -> str:
    """Development only. Binds 127.0.0.1, requires ?token=..., and refuses cross-site pages (Origin check)."""
    import websockets
    token = token or secrets.token_urlsafe(16)

    async def handler(ws):
        from urllib.parse import parse_qs, urlparse
        q = parse_qs(urlparse(ws.request.path).query)
        origin = ws.request.headers.get("Origin", "")
        if not secrets.compare_digest(",".join(q.get("token", [])), token) or not origin_ok(origin):
            await ws.close(code=4403, reason="forbidden")
            return
        loop = asyncio.get_running_loop()

        def write(line: str) -> None:
            asyncio.run_coroutine_threadsafe(ws.send(line), loop)

        bridge = make_bridge(lambda name, data: write(protocol.event(name, data)))
        write(protocol.event("ready", bridge.call("app.hello", {})))
        try:
            async for msg in ws:
                bridge.handle_line(msg if isinstance(msg, str) else msg.decode("utf-8"), write)
        finally:
            bridge.shutdown()

    async def main():
        async with websockets.serve(handler, "127.0.0.1", port, max_size=protocol.MAX_LINE_BYTES):
            await asyncio.Future()

    print(json.dumps({"dev_ws": f"ws://127.0.0.1:{port}/?token={token}"}), flush=True)
    asyncio.run(main())
    return token

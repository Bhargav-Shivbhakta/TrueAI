"""Helpers for the app bridge tests: a bridge on the demo engine that records every event it emits."""

import base64
import io
import threading
import time

from PIL import Image

from app_bridge import demo
from app_bridge.backend_client import FakeBackendClient
from app_bridge.engine import FakeEngine
from app_bridge.protocol import BridgeError
from app_bridge.service import Bridge


class Recorder:
    def __init__(self):
        self.events: list[tuple[str, dict]] = []
        self.cond = threading.Condition()

    def __call__(self, name: str, data: dict) -> None:
        with self.cond:
            self.events.append((name, data))
            self.cond.notify_all()

    def named(self, name: str) -> list[dict]:
        with self.cond:
            return [d for n, d in self.events if n == name]

    def wait(self, name: str, count: int = 1, timeout: float = 5.0, where=lambda d: True) -> list[dict]:
        end = time.monotonic() + timeout
        with self.cond:
            while True:
                found = [d for n, d in self.events if n == name and where(d)]
                if len(found) >= count:
                    return found
                left = end - time.monotonic()
                if left <= 0:
                    raise AssertionError(f"timed out waiting for {count} x {name}; got {[n for n, _ in self.events]}")
                self.cond.wait(left)


def make_bridge(tmp_path, seed=True, backend=None, engine=None) -> tuple[Bridge, Recorder]:
    rec = Recorder()
    bridge = Bridge(rec, backend or FakeBackendClient(), engine or FakeEngine(speed=0, token_delay_s=0), tmp_path)
    if seed:
        demo.seed(bridge.store, bridge.data)
        demo.seed_sessions(bridge.data)
    return bridge, rec


def consent_and_start(bridge: Bridge) -> str:
    sid = bridge.call("consent.prepare", {})["session_id"]
    bridge.call("consent.record", {"session_id": sid, "confirmed": True})
    bridge.call("live.start", {"session_id": sid})
    return sid


def error_code(bridge: Bridge, method: str, params: dict | None = None) -> str:
    try:
        bridge.call(method, params or {})
    except BridgeError as e:
        return e.code
    except Exception as e:
        from app_bridge.service import to_bridge_error
        return to_bridge_error(e).code
    raise AssertionError(f"{method} did not fail")


def png_b64(size=(120, 80)) -> str:
    buf = io.BytesIO()
    Image.new("RGB", size, (200, 220, 210)).save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")

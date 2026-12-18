"""Start the engine: `python -m app_bridge` (the app does this), or `--dev-ws` while building the screens."""

import argparse
import os
import sys
import tempfile
from pathlib import Path

from copilot_core import config

from . import PROTOCOL_VERSION, demo
from .accounts import AccountService
from .backend_client import FakeBackendClient
from .engine import choose_engine
from .service import Bridge
from .transport import StdioTransport, serve_dev_websocket

BACKEND_URL_ENV = "TRUEAI_BACKEND_URL"


def build_accounts(emit, engine_name: str, demo_pass: bool = True, url: str | None = None, store=None):
    """Demo (the in-memory fake, signed in as the sample person) unless the real engine has a backend address:
    then sign-in is real and the token lives in the OS credential store. `demo_pass=False` is "before buying"."""
    url = (os.getenv(BACKEND_URL_ENV, "") if url is None else url).strip()
    if engine_name == "fake" or not url:
        return AccountService(demo=FakeBackendClient(has_pass=demo_pass), emit=emit)
    from .backend_http import urllib_transport  # raises ValueError for an address that isn't https
    from .session_store import KeyringStore
    svc = AccountService.live(urllib_transport(url), store or KeyringStore())
    svc.emit = emit
    return svc


def make_bridge(emit, engine_name: str | None = None, demo_pass: bool = True) -> Bridge:
    engine = choose_engine(engine_name)
    if engine.name == "fake" and not os.getenv("COPILOT_DATA_DIR"):
        data_dir = Path(tempfile.gettempdir()) / "trueai-demo-data"   # demo data never mixes with a real profile
    else:
        data_dir = Path(config.DATA_DIR)
    bridge = Bridge(emit, None, engine, data_dir, accounts=build_accounts(emit, engine.name, demo_pass))
    if engine.name == "fake":
        demo.seed(bridge.store, bridge.data)
        demo.seed_sessions(bridge.data)
    return bridge


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app_bridge")
    ap.add_argument("--engine", choices=["real", "fake"], help="default: TRUEAI_ENGINE, else real")
    ap.add_argument("--dev-ws", type=int, metavar="PORT", help="development only: serve on 127.0.0.1 over WebSocket")
    ap.add_argument("--demo-no-pass", action="store_true", help="demo mode: start as someone who hasn't bought a pass")
    args = ap.parse_args(argv)
    if args.dev_ws:
        if getattr(sys, "frozen", False):   # the packaged engine the app ships: never a socket
            ap.error("--dev-ws is for development only and isn't available in the installed app.")
        serve_dev_websocket(lambda emit: make_bridge(emit, args.engine, not args.demo_no_pass), args.dev_ws)
        return 0
    out = sys.stdout
    for stream in (sys.stdin, out):
        stream.reconfigure(encoding="utf-8", newline="\n") if stream is out else stream.reconfigure(encoding="utf-8")
    sys.stdout = sys.stderr   # a stray print() in any library must never corrupt the protocol stream
    transport = StdioTransport(stdout=out)
    try:
        bridge = make_bridge(transport.emit, args.engine, not args.demo_no_pass)
    except ValueError as e:   # for example a TRUEAI_BACKEND_URL that isn't https
        print(f"TrueAI can't start: {e}", file=sys.stderr)
        return 2
    transport.emit("ready", {**bridge.call("app.hello", {}), "protocol": PROTOCOL_VERSION})
    transport.serve(bridge)
    return 0


if __name__ == "__main__":
    sys.exit(main())

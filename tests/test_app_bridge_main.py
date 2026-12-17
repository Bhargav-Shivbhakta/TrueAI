"""Starts the engine the way the app does (a child process, stdin/stdout) and talks to it."""

import json
import os
import socket
import subprocess
import sys
import time

from app_bridge.__main__ import main


def _env(tmp_path):
    return {**os.environ, "COPILOT_DATA_DIR": str(tmp_path), "TRUEAI_DEMO_SPEED": "0", "PYTHONIOENCODING": "utf-8"}


def test_engine_process_speaks_only_json_on_stdout(tmp_path):
    p = subprocess.Popen([sys.executable, "-m", "app_bridge", "--engine", "fake"], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                         env=_env(tmp_path))
    try:
        ready = json.loads(p.stdout.readline())
        assert ready["event"] == "ready" and ready["data"]["engine"] == "fake" and ready["data"]["protocol"] == 1
        p.stdin.write('{"id": 1, "method": "profile.get"}\n{"id": 2, "method": "nope"}\nnot json\n')
        p.stdin.flush()
        replies = [json.loads(p.stdout.readline()) for _ in range(3)]
        by_id = {r.get("id"): r for r in replies}
        assert by_id[1]["result"]["name"] == "Alex Rivera"
        assert by_id[2]["error"]["code"] == "unknown_method" and by_id[None]["error"]["code"] == "bad_request"
    finally:
        out, _err = p.communicate(timeout=10)   # closes stdin itself (closing it first fails on Python 3.11)
    assert out == "" and p.returncode == 0


def test_main_rejects_an_unknown_engine(capsys):
    try:
        main(["--engine", "psychic"])
    except SystemExit as e:
        assert e.code == 2


def test_dev_websocket_needs_the_token(tmp_path):
    import websockets.sync.client as ws
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = subprocess.Popen([sys.executable, "-m", "app_bridge", "--engine", "fake", "--dev-ws", str(port)],
                         stdout=subprocess.PIPE, text=True, encoding="utf-8", env=_env(tmp_path))
    try:
        url = json.loads(p.stdout.readline())["dev_ws"]
        assert url.startswith(f"ws://127.0.0.1:{port}/?token=")
        for _ in range(50):
            try:
                good = ws.connect(url)
                break
            except OSError:
                time.sleep(0.1)
        with good:
            assert json.loads(good.recv())["event"] == "ready"
            good.send('{"id": 5, "method": "app.hello"}')
            assert json.loads(good.recv())["id"] == 5
        with ws.connect(url.split("token=")[0] + "token=wrong") as bad:
            try:
                bad.recv()
                raise AssertionError("a wrong token must be refused")
            except Exception as e:
                assert "4403" in str(e) or "forbidden" in str(e)
    finally:
        p.terminate()
        p.wait(timeout=10)

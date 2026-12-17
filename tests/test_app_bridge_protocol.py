import io
import json

import pytest

from app_bridge import protocol
from app_bridge.protocol import BridgeError
from app_bridge.transport import StdioTransport
from tests._bridge_helpers import make_bridge


def test_parse_request_ok_and_notification():
    r = protocol.parse_request('{"id": 3, "method": "app.hello", "params": {"a": 1}}')
    assert (r.id, r.method, r.params) == (3, "app.hello", {"a": 1})
    n = protocol.parse_request('{"method": "mock.mic"}')
    assert n.id is None and n.params == {}


@pytest.mark.parametrize("line", ["not json", "[]", '{"id": 1}', '{"id": true, "method": "x"}',
                                  '{"id": 1, "method": "x", "params": 5}', '{"id": [], "method": "x"}'])
def test_parse_request_rejects_bad_input_with_plain_message(line):
    with pytest.raises(BridgeError) as e:
        protocol.parse_request(line)
    assert e.value.code == "bad_request" and e.value.message.endswith(".")


def test_parse_request_too_large():
    with pytest.raises(BridgeError) as e:
        protocol.parse_request("x" * (protocol.MAX_LINE_BYTES + 1))
    assert e.value.code == "too_large"


def test_encode_is_one_line_and_keeps_unicode():
    line = protocol.ok(1, {"text": "line\nbreak “quoted”"})
    assert "\n" not in line and "“quoted”" in line
    assert json.loads(protocol.fail(2, BridgeError("x", "m", {"k": 1})))["error"] == {"code": "x", "message": "m",
                                                                                      "data": {"k": 1}}
    assert json.loads(protocol.event("e"))["data"] == {}


def test_encode_handles_dataclasses_and_rejects_unknown_objects():
    from app_bridge.backend_client import Account
    assert json.loads(protocol.ok(1, Account("a", "b", "c")))["result"]["email"] == "b"
    with pytest.raises(TypeError):
        protocol.encode({"x": object()})


def test_handle_line_unknown_method_and_bad_line(tmp_path):
    bridge, _ = make_bridge(tmp_path)
    out = []
    bridge.handle_line("garbage", out.append)
    assert json.loads(out[0])["error"]["code"] == "bad_request"
    bridge.handle_line('{"id": 9, "method": "nope.nothing"}', out.append)
    bridge.pool.shutdown(wait=True)
    resp = json.loads(out[1])
    assert resp["id"] == 9 and resp["error"]["code"] == "unknown_method"


def test_unexpected_errors_are_reported_by_type_only(tmp_path, capsys):
    bridge, _ = make_bridge(tmp_path)

    def boom(_p):
        raise KeyError("secret user text")
    bridge.methods["boom"] = boom
    out = []
    bridge.handle_line('{"id": 1, "method": "boom"}', out.append)
    bridge.handle_line('{"method": "boom"}', out.append)   # a notification gets no response
    bridge.pool.shutdown(wait=True)
    assert len(out) == 1
    err = json.loads(out[0])["error"]
    assert err["code"] == "internal" and "KeyError" in err["message"] and "secret" not in err["message"]


def test_stdio_transport_round_trip(tmp_path):
    bridge, _ = make_bridge(tmp_path)
    stdin = io.StringIO('{"id": 1, "method": "app.hello"}\n\n{"id": 2, "method": "settings.get"}\n')
    stdout = io.StringIO()
    t = StdioTransport(stdin, stdout)
    t.emit("ready", {"x": 1})
    t.serve(bridge)
    bridge.pool.shutdown(wait=True)
    lines = [json.loads(x) for x in stdout.getvalue().splitlines()]
    assert lines[0] == {"event": "ready", "data": {"x": 1}}
    assert {x["id"] for x in lines[1:]} <= {1, 2}


def test_stdio_refuses_an_oversized_line_without_reading_it_whole(monkeypatch, tmp_path):
    from app_bridge import transport
    monkeypatch.setattr(protocol, "MAX_LINE_BYTES", 100)
    reads = []

    class Spy(io.StringIO):
        def readline(self, size=-1):
            reads.append(size)
            return super().readline(size)
    out = io.StringIO()
    t = transport.StdioTransport(Spy("x" * 1000 + "\n" + '{"id": 2, "method": "app.hello"}\n'), out)
    b, _ = make_bridge(tmp_path)
    t.serve(b)
    lines = [json.loads(x) for x in out.getvalue().splitlines()]
    assert lines[0]["error"]["code"] == "too_large"
    assert all(0 < r <= 101 for r in reads)          # never an unbounded read
    assert len(reads) >= 3                            # the long line, the request after it, then the end


def test_dev_websocket_accepts_only_local_pages():
    from app_bridge.transport import origin_ok
    assert origin_ok("") and origin_ok("http://127.0.0.1:1420") and origin_ok("http://localhost:1420")
    for bad in ("http://127.0.0.1.evil.example", "http://localhost.evil.example:1420", "https://example.org",
                "null", "http://127.0.0.2:1420", "file://"):
        assert not origin_ok(bad), bad

"""Wire format: one JSON object per line, UTF-8, in both directions.

  request   {"id": 7, "method": "live.start", "params": {...}}
  response  {"id": 7, "ok": true, "result": {...}}
            {"id": 7, "ok": false, "error": {"code": "...", "message": "..."}}
  event     {"event": "live.token", "data": {...}}           (engine to app only, no id)

Error messages are written for the person using the app: what happened and what to do next.
"""

import json
from dataclasses import dataclass, field
from typing import Any

MAX_LINE_BYTES = 40_000_000  # a 25 MB photo is about 34 MB as base64


class BridgeError(Exception):
    """A request failed. `code` is stable for the UI to branch on; `message` is shown to the user as is."""

    def __init__(self, code: str, message: str, data: dict | None = None):
        super().__init__(message)
        self.code, self.message, self.data = code, message, data or {}

    def to_dict(self) -> dict:
        out = {"code": self.code, "message": self.message}
        if self.data:
            out["data"] = self.data
        return out


@dataclass
class Request:
    id: int | str | None
    method: str
    params: dict = field(default_factory=dict)


def parse_request(line: str | bytes) -> Request:
    """Parse one request line. Raises BridgeError('bad_request') with a message that names the problem."""
    if len(line) > MAX_LINE_BYTES:
        raise BridgeError("too_large", "That file is too large to send. Pick a smaller one.")
    try:
        obj = json.loads(line)
    except (ValueError, UnicodeDecodeError) as e:
        raise BridgeError("bad_request", f"The app sent something the engine could not read ({type(e).__name__}).") \
            from None
    if not isinstance(obj, dict) or not isinstance(obj.get("method"), str):
        raise BridgeError("bad_request", "The app sent a request without a method.")
    rid = obj.get("id")   # no id = a notification: the engine runs it and sends no response
    if rid is not None and (not isinstance(rid, (int, str)) or isinstance(rid, bool)):
        raise BridgeError("bad_request", "The app sent a request with an id the engine can't use.")
    params = obj.get("params", {})
    if not isinstance(params, dict):
        raise BridgeError("bad_request", "The request's params must be an object.")
    return Request(rid, obj["method"], params)


def encode(obj: dict[str, Any]) -> str:
    """One line of JSON, no embedded newlines (json.dumps escapes them), non-ASCII kept as is."""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=_default)


def _default(o):
    if hasattr(o, "to_dict"):
        return o.to_dict()
    if hasattr(o, "__dataclass_fields__"):
        from dataclasses import asdict
        return asdict(o)
    raise TypeError(f"{type(o).__name__} is not JSON serialisable")


def ok(rid, result) -> str:
    return encode({"id": rid, "ok": True, "result": result})


def fail(rid, err: BridgeError) -> str:
    return encode({"id": rid, "ok": False, "error": err.to_dict()})


def event(name: str, data: dict | None = None) -> str:
    return encode({"event": name, "data": data or {}})

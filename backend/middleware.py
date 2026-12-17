"""Request size limit and request logging, as plain ASGI middleware (no body is ever read for logging)."""

import json
import time
import uuid

from .logging_setup import get_logger

TOO_BIG = {"error": {"code": "too_large", "message": "That request is too big. The app should never send this much."}}


class RequestGuard:
    def __init__(self, app, max_body_bytes: int):
        self.app, self.max = app, max_body_bytes
        self.log = get_logger()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        start, status, seen = time.perf_counter(), 0, 0
        state = {"rejected": False, "answered": False}
        declared = dict(scope["headers"]).get(b"content-length")
        if declared and declared.isdigit() and int(declared) > self.max:
            state["rejected"] = True

        async def limited_receive():
            nonlocal seen
            if state["rejected"]:
                return {"type": "http.disconnect"}
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > self.max:
                    # Never hand the app a truncated body: it could parse a valid prefix and act on it.
                    # A disconnect makes the framework abandon the request before the handler runs.
                    state["rejected"] = True
                    return {"type": "http.disconnect"}
            return msg

        async def answer_413():
            nonlocal status
            if state["answered"]:
                return
            state["answered"], status = True, 413
            body = json.dumps(TOO_BIG).encode()
            await send({"type": "http.response.start", "status": 413, "headers": [
                (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": body})

        async def wrapped_send(msg):
            nonlocal status
            if state["rejected"]:
                if msg["type"] in ("http.response.start", "http.response.body"):
                    return await answer_413()  # replace whatever the app produced
                return await send(msg)
            if msg["type"] == "http.response.start":
                status = msg["status"]
            return await send(msg)

        try:
            if state["rejected"]:  # declared too big: don't even start the app
                return await answer_413()
            try:
                await self.app(scope, limited_receive, wrapped_send)
            except Exception:
                if not state["rejected"]:
                    raise
            if state["rejected"]:
                await answer_413()
        finally:
            route = scope.get("route")
            self.log.info("request", extra={
                "method": scope["method"], "route": getattr(route, "path", "?"), "status": status,
                "ms": round((time.perf_counter() - start) * 1000), "request_id": uuid.uuid4().hex[:12]})

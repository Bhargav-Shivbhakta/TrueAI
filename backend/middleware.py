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
        start, status, seen, rejected = time.perf_counter(), 0, 0, False
        declared = dict(scope["headers"]).get(b"content-length")
        if declared and declared.isdigit() and int(declared) > self.max:
            rejected = True

        async def limited_receive():
            nonlocal seen, rejected
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > self.max:
                    rejected = True
                    return {"type": "http.request", "body": b"", "more_body": False}
            return msg

        async def wrapped_send(msg):
            nonlocal status
            if msg["type"] == "http.response.start":
                status = msg["status"]
            if not rejected or msg["type"] not in ("http.response.start", "http.response.body"):
                return await send(msg)
            # Replace whatever the app produced with a 413
            if msg["type"] == "http.response.start":
                body = json.dumps(TOO_BIG).encode()
                status = 413
                await send({"type": "http.response.start", "status": 413, "headers": [
                    (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
                await send({"type": "http.response.body", "body": body})

        try:
            if rejected:  # declared too big: don't even start the app
                await wrapped_send({"type": "http.response.start", "status": 413, "headers": []})
                return
            await self.app(scope, limited_receive, wrapped_send)
        finally:
            route = scope.get("route")
            self.log.info("request", extra={
                "method": scope["method"], "route": getattr(route, "path", "?"), "status": status,
                "ms": round((time.perf_counter() - start) * 1000), "request_id": uuid.uuid4().hex[:12]})

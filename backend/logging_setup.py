"""Structured JSON logs. They carry method, route, status and timing: never request bodies, tokens or emails."""

import json
import logging
from datetime import datetime, timezone

SAFE_FIELDS = ("method", "route", "status", "ms", "request_id", "event", "account", "email_tag")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "level": record.levelname,
               "msg": record.getMessage()}
        out.update({k: getattr(record, k) for k in SAFE_FIELDS if hasattr(record, k)})
        return json.dumps(out)


def get_logger() -> logging.Logger:
    log = logging.getLogger("trueai")
    if not log.handlers:
        h = logging.StreamHandler()
        h.setFormatter(JsonFormatter())
        log.addHandler(h)
        log.setLevel(logging.INFO)
        log.propagate = False
    return log

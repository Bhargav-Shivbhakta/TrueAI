"""Errors that carry a plain-language message the app can show as is."""


class ApiError(Exception):
    """extra: more fields for the error body (numbers and booleans only, never anything the sender typed).
    headers: response headers, such as Retry-After."""

    def __init__(self, status: int, code: str, message: str, *, extra: dict | None = None,
                 headers: dict[str, str] | None = None):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message
        self.extra, self.headers = extra or {}, headers or {}


def retry_later(code: str, message: str, seconds: float) -> ApiError:
    """A 429 that says when to try again, in the body and in the Retry-After header (whole seconds, at least 1)."""
    s = max(1, int(-(-seconds // 1)))
    return ApiError(429, code, message, extra={"retry_after_seconds": s}, headers={"Retry-After": str(s)})

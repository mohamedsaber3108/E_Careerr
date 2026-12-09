"""Request ids (AUDIT 13): every request has one, the response carries it, and every log line can show it.

`RequestIdMiddleware` takes the caller's `X-Request-ID` when it is safe (1 to 64 characters of letters, digits,
`-`, `_`, `.`), otherwise makes a UUID4 hex. The id goes into the response header, into a context variable read by
`RequestIdFilter` (a logging filter that sets `record.request_id`), and into structlog's context so JSON logs carry it.
"""
from __future__ import annotations

import contextvars
import logging
import re
import uuid

logger = logging.getLogger(__name__)

HEADER = "X-Request-ID"
META_KEY = "HTTP_X_REQUEST_ID"
MAX_LEN = 64
_SAFE = re.compile(r"[A-Za-z0-9._\-]{1,%d}" % MAX_LEN)  # used with fullmatch: `$` would accept a trailing newline

_current: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")


def current_request_id() -> str:
    return _current.get()


def clean_request_id(value: str | None) -> str | None:
    """The caller's id if it is safe to echo into headers and logs, else None."""
    if value and _SAFE.fullmatch(value):
        return value
    return None


def new_request_id() -> str:
    return uuid.uuid4().hex


class RequestIdFilter(logging.Filter):
    """Adds ``request_id`` to every record that passes (``-`` outside a request, for example in Celery)."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = _current.get()
        return True


class RequestIdMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        rid = clean_request_id(request.META.get(META_KEY)) or new_request_id()
        request.request_id = rid
        token = _current.set(rid)
        try:
            import structlog

            structlog.contextvars.bind_contextvars(request_id=rid)
        except Exception:  # logging must never break a request
            logger.warning("request_id.__call__: suppressed error", exc_info=True)
        try:
            response = self.get_response(request)
        finally:
            _current.reset(token)
            try:
                import structlog

                structlog.contextvars.unbind_contextvars("request_id")
            except Exception:
                logger.warning("request_id.__call__: suppressed error", exc_info=True)
        response[HEADER] = rid
        return response

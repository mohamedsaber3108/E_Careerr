"""Error tracking over the Sentry protocol (GlitchTip speaks the same one).

Off unless the SENTRY_DSN env name is set: with no DSN, sentry_sdk is never
imported and nothing touches the network. Spec 09 task 2.

Privacy: send_default_pii is False and before_send runs scrub_event, which drops
request bodies, cookies and auth headers, redacts emails, tokens and CV text.
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any

logger = logging.getLogger(__name__)

REDACTED = "[Filtered]"
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_BEARER_RE = re.compile(r"(?i)\b(bearer|token|basic)\s+[A-Za-z0-9._~+/=\-]{8,}")
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]*")
# Substrings of a key name whose value is never sent.
_SENSITIVE_KEYS = (
    "password", "passwd", "secret", "token", "authorization", "cookie", "csrf",
    "api_key", "apikey", "dsn", "session", "email", "phone", "cv", "resume",
    "cover_letter", "transcript", "prompt", "body", "content", "otp", "mfa",
)
_state = {"initialised": False}


def _is_sensitive_key(key: Any) -> bool:
    k = str(key).lower()
    return any(s in k for s in _SENSITIVE_KEYS)


def _scrub_text(text: str) -> str:
    text = _EMAIL_RE.sub(REDACTED, text)
    text = _JWT_RE.sub(REDACTED, text)
    return _BEARER_RE.sub(lambda m: f"{m.group(1)} {REDACTED}", text)


def _scrub(value: Any, depth: int = 0) -> Any:
    if depth > 8:
        return REDACTED
    if isinstance(value, dict):
        return {k: (REDACTED if _is_sensitive_key(k) else _scrub(v, depth + 1)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_scrub(v, depth + 1) for v in value]
    if isinstance(value, str):
        return _scrub_text(value)
    return value


def scrub_event(event: dict, hint: Any = None) -> dict:
    """before_send hook. Never raises: on any error the event is dropped."""
    try:
        request = event.get("request")
        if isinstance(request, dict):
            for key in ("data", "cookies", "query_string"):
                request.pop(key, None)
            headers = request.get("headers")
            if isinstance(headers, dict):
                request["headers"] = {k: (REDACTED if _is_sensitive_key(k) else v) for k, v in headers.items()}
            if isinstance(request.get("url"), str):
                request["url"] = _scrub_text(request["url"])
        user = event.get("user")
        if isinstance(user, dict):
            event["user"] = {"id": user["id"]} if user.get("id") is not None else {}
        for key in ("extra", "contexts", "tags", "breadcrumbs", "exception", "message", "logentry", "transaction"):
            if key in event:
                event[key] = _scrub(event[key])
        return event
    except Exception:  # an unscrubbed event must never leave the process
        logger.warning("error_tracking_scrub_failed", exc_info=True)
        return None  # type: ignore[return-value]


def _rate(name: str, default: float) -> float:
    try:
        value = float(os.getenv(name, "").strip() or default)
    except ValueError:
        return default
    return value if 0.0 <= value <= 1.0 else default


def init_error_tracking() -> bool:
    """Start the SDK once. Returns True only when a DSN is set and the SDK started."""
    dsn = os.getenv("SENTRY_DSN", "").strip()
    if not dsn:
        return False
    if _state["initialised"]:
        return True
    import sentry_sdk
    from sentry_sdk.integrations.celery import CeleryIntegration
    from sentry_sdk.integrations.django import DjangoIntegration

    from apps.core.version import deployed_git_sha

    sentry_sdk.init(
        dsn=dsn,
        environment=os.getenv("DJANGO_ENVIRONMENT", "production"),
        release=deployed_git_sha(),
        integrations=[DjangoIntegration(), CeleryIntegration()],
        send_default_pii=False,
        max_request_body_size="never",
        include_local_variables=False,
        traces_sample_rate=_rate("SENTRY_TRACES_SAMPLE_RATE", 0.0),
        profiles_sample_rate=0.0,
        sample_rate=_rate("SENTRY_ERROR_SAMPLE_RATE", 1.0),
        before_send=scrub_event,
        before_breadcrumb=lambda crumb, hint: None if crumb.get("category") == "httplib" else crumb,
    )
    _state["initialised"] = True
    return True

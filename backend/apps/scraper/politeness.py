"""
O19-8.1 S2: politeness layer for every outbound scraper HTTP call.

Connectors call `politeness.call(requests.get, url, ...)` instead of
`requests.get(url, ...)`. Passing the function keeps existing test patches
(`apps.scraper.ats.<x>.requests.get`) working. The layer adds:

- an identified User-Agent (settings.SCRAPER_USER_AGENT) unless the caller
  set one;
- a default timeout (15 s) when none is given;
- a minimum gap between two calls to the same host
  (settings.SCRAPER_MIN_INTERVAL_SECONDS, default 1.0);
- a bounded retry on 429 and 503 that honours Retry-After (capped), at most
  MAX_RETRIES times. Other status codes and errors go back to the caller
  unchanged.

The per-host gap is per process. Several Celery workers each keep their own
gap; a shared (Redis) limiter is a later step.
"""
from __future__ import annotations

import logging
import math
import threading
import time
from typing import Callable
from urllib.parse import urlsplit

from django.conf import settings

logger = logging.getLogger(__name__)

DEFAULT_USER_AGENT = "E-Career-JobBot/1.0 (+https://jobs.usamif.com)"
DEFAULT_TIMEOUT = 15
DEFAULT_MIN_INTERVAL = 1.0
MAX_RETRIES = 2
RETRY_AFTER_CAP = 30.0
RETRY_STATUSES = (429, 503)

_lock = threading.Lock()
_last_call: dict[str, float] = {}

# Indirection so tests can run without real waiting.
_sleep: Callable[[float], None] = time.sleep
_now: Callable[[], float] = time.monotonic


def _user_agent() -> str:
    return getattr(settings, "SCRAPER_USER_AGENT", "") or DEFAULT_USER_AGENT


def _min_interval() -> float:
    try:
        return max(0.0, float(getattr(settings, "SCRAPER_MIN_INTERVAL_SECONDS", DEFAULT_MIN_INTERVAL)))
    except (TypeError, ValueError):
        return DEFAULT_MIN_INTERVAL


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def _wait_for_host(host: str) -> None:
    gap = _min_interval()
    if not host or gap <= 0:
        return
    with _lock:
        last = _last_call.get(host)
        now = _now()
        wait = 0.0 if last is None else (last + gap) - now
        # Reserve the slot before sleeping so two threads do not both go.
        _last_call[host] = now + max(0.0, wait)
    if wait > 0:
        _sleep(wait)


def _retry_after(response) -> float:
    raw = (getattr(response, "headers", None) or {}).get("Retry-After", "")
    try:
        seconds = float(raw)
    except (TypeError, ValueError):
        seconds = 0.0
    if not math.isfinite(seconds) or seconds <= 0:  # nan or inf would break sleep()
        seconds = _min_interval() or 1.0
    return min(seconds, RETRY_AFTER_CAP)


def call(fn: Callable, url: str, *args, **kwargs):
    """Run one HTTP call (requests.get / requests.post / session method) politely."""
    headers = dict(kwargs.pop("headers", None) or {})
    if not any(k.lower() == "user-agent" for k in headers):
        headers["User-Agent"] = _user_agent()
    kwargs["headers"] = headers
    kwargs.setdefault("timeout", DEFAULT_TIMEOUT)

    host = _host(url)
    attempt = 0
    while True:
        _wait_for_host(host)
        response = fn(url, *args, **kwargs)
        status = getattr(response, "status_code", None)
        if status not in RETRY_STATUSES or attempt >= MAX_RETRIES:
            return response
        attempt += 1
        delay = _retry_after(response)
        logger.info("scraper_polite_retry host=%s status=%s attempt=%s delay=%.1f", host, status, attempt, delay)
        _sleep(delay)


def reset() -> None:
    """Forget per-host timings (tests)."""
    with _lock:
        _last_call.clear()

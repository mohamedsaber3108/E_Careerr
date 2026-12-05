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

The per-host slot is reserved atomically: under a thread lock and under an
flock on a per-host file in settings.SCRAPER_SLOT_DIR (default: a folder in the
system temp dir), so all workers on one machine share it. The cache is not
used (it is locmem in tests). Workers on different machines still do not share.
"""
from __future__ import annotations

import logging
import math
import os
import re
import stat
import tempfile
import threading
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Callable
from urllib.parse import urlsplit

from django.conf import settings

try:
    import fcntl
except ImportError:  # e.g. Windows: fall back to the per-process gap
    fcntl = None

logger = logging.getLogger(__name__)

DEFAULT_USER_AGENT = "E-Career-JobBot/1.0 (+https://jobs.usamif.com)"
DEFAULT_TIMEOUT = 15
DEFAULT_MIN_INTERVAL = 1.0
MAX_RETRIES = 2
RETRY_AFTER_CAP = 30.0
RETRY_STATUSES = (429, 503)

# A stored time further ahead than this is stale (clock reset) and ignored, so a
# worker never sleeps longer than this because of the slot file.
MAX_QUEUE_SECONDS = 60.0
_warned = False

_lock = threading.Lock()
_last_call: dict[str, float] = {}

# Indirection so tests can run without real waiting. Wall clock, because the
# reserved times are shared between processes.
_sleep: Callable[[float], None] = time.sleep
_now: Callable[[], float] = time.time


def _http_date_seconds(raw) -> float:
    """Seconds until an HTTP-date Retry-After; 0.0 when it is not a valid date."""
    try:
        when = parsedate_to_datetime(raw)
    except (TypeError, ValueError, IndexError):
        return 0.0
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return (when - datetime.now(timezone.utc)).total_seconds()


def _user_agent() -> str:
    return getattr(settings, "SCRAPER_USER_AGENT", "") or DEFAULT_USER_AGENT


def _min_interval() -> float:
    try:
        return max(0.0, float(getattr(settings, "SCRAPER_MIN_INTERVAL_SECONDS", DEFAULT_MIN_INTERVAL)))
    except (TypeError, ValueError):
        return DEFAULT_MIN_INTERVAL


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def _slot_dir() -> str:
    return getattr(settings, "SCRAPER_SLOT_DIR", "") or os.path.join(tempfile.gettempdir(), "ecareer-scraper-slots")


def _slot_path(host: str) -> str:
    return os.path.join(_slot_dir(), re.sub(r"[^a-z0-9.-]", "_", host) + ".slot")


def _warn_fallback(reason: str) -> None:
    global _warned
    if not _warned:
        _warned = True
        logger.warning(
            "scraper_slot_dir_unusable dir=%s reason=%s; using the per-process gap only",
            _slot_dir(), reason,
        )


def _check_slot_dir() -> None:
    """Create the slot dir (0700) and require a real dir, owned by us, closed to others."""
    path = _slot_dir()
    os.makedirs(path, mode=0o700, exist_ok=True)
    st = os.lstat(path)  # lstat: a symlink is not followed
    if not stat.S_ISDIR(st.st_mode):
        raise OSError("slot dir is not a real directory (symlink?)")
    if hasattr(os, "getuid") and st.st_uid != os.getuid():
        raise OSError("slot dir is not owned by the current user")
    if st.st_mode & 0o077:
        raise OSError("slot dir is open to group or others (need mode 0700)")


def _reserve_shared(host: str, gap: float, now: float):
    """Reserve under an flock on a per-host file, so every process agrees.

    Returns the reserved time, or None when the lock dir is unusable.
    """
    if fcntl is None:
        _warn_fallback("fcntl is not available on this platform")
        return None
    try:
        _check_slot_dir()
        fd = os.open(_slot_path(host), os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except OSError as exc:
        _warn_fallback(str(exc))
        return None
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            last = float(os.read(fd, 64).decode() or "nan")
        except ValueError:
            last = math.nan
        # A missing, unreadable or far-future value (clock reset) is ignored.
        if not math.isfinite(last) or last > now + MAX_QUEUE_SECONDS:
            last = None
        slot = now if last is None else max(now, last + gap)
        os.lseek(fd, 0, os.SEEK_SET)
        os.ftruncate(fd, 0)
        os.write(fd, repr(slot).encode())
        return slot
    except OSError:
        return None
    finally:
        os.close(fd)  # also releases the flock


def _reserve_slot(host: str) -> float:
    """Atomically pick the next allowed time for `host` (a wall-clock time).

    Check and set happen under a thread lock and a cross-process file lock.
    """
    gap = _min_interval()
    with _lock:
        now = _now()
        slot = _reserve_shared(host, gap, now)
        if slot is None:  # shortcut: no usable lock dir, so the gap is per process only.
            last = _last_call.get(host)
            slot = now if last is None else max(now, last + gap)
        _last_call[host] = slot
    return slot


def _wait_for_host(host: str) -> None:
    if not host or _min_interval() <= 0:
        return
    wait = _reserve_slot(host) - _now()
    if wait > 0:
        _sleep(min(wait, MAX_QUEUE_SECONDS))


def wait_for_url_host(url: str) -> None:
    """Block until the per-host gap allows the next call to `url`'s host."""
    _wait_for_host(_host(url))


def _retry_after(response) -> float:
    raw = (getattr(response, "headers", None) or {}).get("Retry-After", "")
    try:
        seconds = float(raw)
    except (TypeError, ValueError):
        seconds = _http_date_seconds(raw)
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
    global _warned
    with _lock:
        _last_call.clear()
        _warned = False
        try:
            for name in os.listdir(_slot_dir()):
                if name.endswith(".slot"):
                    os.remove(os.path.join(_slot_dir(), name))
        except OSError:
            pass

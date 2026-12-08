"""Per-source run limits and filters (admin control plane M13.2b) and bounded backfill windows (M13.2d).

Everything here only NARROWS what a run keeps or fetches. It never widens a source's reach and never touches the
legality rules (robots, terms review, compliance gate, SSRF guard, politeness): those stay in compliance.py,
pipeline/ssrf_guard.py and politeness.py and run before and around this code.

* filters: Source.categories / locations / languages. An empty list means "no filter". A job is kept when it
  matches at least one entry of every non-empty list (case-insensitive substring on the job's own text fields).
  A job that carries no language information is kept by the language filter (it cannot be judged).
* page limit: Source.max_pages_per_run is published in a context variable for the length of one run; paginated
  connectors read it through `page_cap()`. A connector that makes one request per run is not affected.
* rate: Source.rate_limit_override (requests per minute) is checked once per run through the orchestrator's
  existing limiter.
* window: a backfill run keeps only jobs whose own posted date falls inside [start, end].
"""
from __future__ import annotations

import contextlib
import contextvars
import logging
import time
from datetime import date, datetime, timedelta, timezone as dt_timezone
from typing import Iterable

logger = logging.getLogger(__name__)

MAX_BACKFILL_DAYS = 90
RATE_WAIT_SECONDS = 20  # one bounded wait when the per-source rate limit is used up

_max_pages: contextvars.ContextVar = contextvars.ContextVar("scraper_max_pages", default=None)


class RunLimitError(Exception):
    """A per-source limit stopped the run before it fetched anything."""


# ── filters ──────────────────────────────────────────────────────────────────
def _clean_list(values) -> list[str]:
    if not isinstance(values, (list, tuple)):
        return []
    return [str(v).strip().lower() for v in values if str(v).strip()]


def _text(job: dict, *keys) -> str:
    parts = []
    for key in keys:
        value = job.get(key)
        if isinstance(value, (list, tuple)):
            parts.extend(str(v) for v in value)
        elif value:
            parts.append(str(value))
    return " ".join(parts).lower()


def apply_filters(jobs: list, source) -> tuple[list, dict]:
    """Keep the jobs inside the source's allowed categories, locations and languages. Returns (kept, dropped counts)."""
    cats = _clean_list(getattr(source, "categories", None))
    locs = _clean_list(getattr(source, "locations", None))
    langs = _clean_list(getattr(source, "languages", None))
    if not (cats or locs or langs):
        return jobs, {}
    dropped = {"category": 0, "location": 0, "language": 0}
    kept = []
    for job in jobs:
        if not isinstance(job, dict):
            kept.append(job)
            continue
        if cats and not any(c in _text(job, "category", "categories", "department", "team", "title") for c in cats):
            dropped["category"] += 1
            continue
        if locs and not any(c in _text(job, "location", "locations", "country", "city") for c in locs):
            dropped["location"] += 1
            continue
        if langs:
            lang = _text(job, "language", "languages", "lang")
            if lang and not any(c in lang for c in langs):
                dropped["language"] += 1
                continue
        kept.append(job)
    return kept, {k: v for k, v in dropped.items() if v}


# ── page limit ───────────────────────────────────────────────────────────────
@contextlib.contextmanager
def page_limit(source):
    token = _max_pages.set(getattr(source, "max_pages_per_run", None) or None)
    try:
        yield
    finally:
        _max_pages.reset(token)


def page_cap(default: int) -> int:
    """Pages a paginated connector may fetch: the source's limit, never above the connector's own cap."""
    cap = _max_pages.get()
    return min(default, cap) if cap else default


def page_ceiling(max_total: int, page_size: int) -> int:
    """Same, for connectors that count records (offset < ceiling)."""
    cap = _max_pages.get()
    return min(max_total, cap * page_size) if cap else max_total


# ── rate ─────────────────────────────────────────────────────────────────────
def enforce_rate(source) -> None:
    """Only when the source has its own limit. Waits once (bounded), then stops the run with RunLimitError."""
    override = getattr(source, "rate_limit_override", None)
    if override is None:
        return
    from .orchestrator import orchestrator

    platform = (source.ats_platform or "").lower()
    if orchestrator.check_rate_limit(platform, override):
        return
    time.sleep(RATE_WAIT_SECONDS)
    if not orchestrator.check_rate_limit(platform, override):
        raise RunLimitError(f"per-source rate limit of {override} requests/minute is used up")


# ── backfill window ──────────────────────────────────────────────────────────
def parse_window(start, end, today: date | None = None) -> tuple[datetime, datetime]:
    """Validate a backfill range: dates, start <= end, not in the future, at most MAX_BACKFILL_DAYS long."""
    today = today or datetime.now(dt_timezone.utc).date()
    if not isinstance(start, date) or not isinstance(end, date):
        raise ValueError("Both dates are required.")
    if start > end:
        raise ValueError("The start date is after the end date.")
    if end > today:
        raise ValueError("The end date is in the future.")
    if (end - start).days + 1 > MAX_BACKFILL_DAYS:
        raise ValueError(f"The range is longer than {MAX_BACKFILL_DAYS} days.")
    lo = datetime.combine(start, datetime.min.time(), tzinfo=dt_timezone.utc)
    hi = datetime.combine(end, datetime.min.time(), tzinfo=dt_timezone.utc) + timedelta(days=1)
    return lo, hi


def _posted(value) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=dt_timezone.utc)
    if isinstance(value, (int, float)):
        seconds = value / 1000 if value > 1e11 else value  # epoch seconds or milliseconds (Lever)
        try:
            return datetime.fromtimestamp(seconds, dt_timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=dt_timezone.utc)


def apply_window(jobs: Iterable, window: tuple[datetime, datetime]) -> list:
    """Keep jobs posted inside [lo, hi). A job with no readable posted date is not kept: it cannot be shown to be in range."""
    lo, hi = window
    kept = []
    for job in jobs:
        posted = _posted(job.get("posted_at") if isinstance(job, dict) else None)
        if posted is not None and lo <= posted < hi:
            kept.append(job)
    return kept

"""Per-source schedule: a cron expression or a fixed interval, in one text field (`Source.schedule_cron`).

    "0 */6 * * *"   cron (five fields, UTC)
    "every 30m"     interval: every 30 minutes ("m", "h" or "d"; 15 minutes up to 30 days)

The beat dispatcher reads this field from the database on every tick, so a change made in the console is
honored at the next tick with no restart. An interval counts from the last run start; cron is evaluated from the
last run start too, so a missed tick runs once and never in a burst.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Optional

from croniter import croniter
from django.utils import timezone

DEFAULT_SPEC = "0 */6 * * *"
MIN_INTERVAL = timedelta(minutes=15)
MAX_INTERVAL = timedelta(days=30)
_INTERVAL = re.compile(r"^\s*every\s+(\d{1,4})\s*([mhd])\s*$", re.I)
_UNITS = {"m": timedelta(minutes=1), "h": timedelta(hours=1), "d": timedelta(days=1)}


def parse_interval(spec: str) -> Optional[timedelta]:
    """timedelta for an interval spec, None when `spec` is not one. Out-of-range intervals raise ValueError."""
    m = _INTERVAL.match(spec or "")
    if not m:
        return None
    delta = int(m.group(1)) * _UNITS[m.group(2).lower()]
    if not (MIN_INTERVAL <= delta <= MAX_INTERVAL):
        raise ValueError("An interval must be between 15 minutes and 30 days.")
    return delta


def is_valid(spec: str) -> bool:
    try:
        return parse_interval(spec) is not None or croniter.is_valid((spec or "").strip())
    except ValueError:
        return False


def next_run(spec: str, last_run: Optional[datetime], now: Optional[datetime] = None) -> Optional[datetime]:
    """When the source is next due. A source that never ran is due now. None for an invalid spec."""
    spec = (spec or "").strip() or DEFAULT_SPEC
    now = now or timezone.now()
    if last_run is None:
        return now
    try:
        delta = parse_interval(spec)
    except ValueError:
        return None
    if delta is not None:
        return last_run + delta
    if not croniter.is_valid(spec):
        return None
    return croniter(spec, last_run).get_next(datetime)


def is_due(spec: str, last_run: Optional[datetime], now: Optional[datetime] = None) -> bool:
    now = now or timezone.now()
    due = next_run(spec, last_run, now)
    return due is not None and now >= due

"""03-scraping task 2: quotas, run history and the dead-letter list for the Source console.

Quotas: a source's effective cap for one run is the smallest of its per-run cap, what is left of its
daily and weekly caps, and what is left of the global daily cap. Usage is read from ScraperRun
(created + updated per run), so the numbers match the run history the admin sees.
The global cap lives in the metadata of the `scraping` feature flag (no new table).
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.db.models import Sum
from django.utils import timezone

from .models import ScraperDeadLetter, ScraperRun

logger = logging.getLogger(__name__)
GLOBAL_CAP_KEY = "global_max_jobs_per_day"


def global_daily_cap() -> int | None:
    from apps.core.models import FeatureFlag

    value = (FeatureFlag.objects.filter(key="scraping").values_list("metadata", flat=True).first() or {}).get(GLOBAL_CAP_KEY)
    return int(value) if value else None


def persisted_since(since, source=None) -> int:
    qs = ScraperRun.objects.filter(started_at__gte=since)
    if source is not None:
        qs = qs.filter(source=source)
    agg = qs.aggregate(c=Sum("created"), u=Sum("updated"))
    return int(agg["c"] or 0) + int(agg["u"] or 0)


def global_used_today() -> int:
    now = timezone.now()
    return persisted_since(now.replace(hour=0, minute=0, second=0, microsecond=0))


def quota_status(source) -> dict:
    now = timezone.now()
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = day_start - timedelta(days=day_start.weekday())
    used_day, used_week = persisted_since(day_start, source), persisted_since(week_start, source)
    global_cap = global_daily_cap()
    return {
        "per_run": source.max_jobs_per_run,
        "day": {"cap": source.max_jobs_per_day, "used": used_day},
        "week": {"cap": source.max_jobs_per_week, "used": used_week},
        "global_day": {"cap": global_cap, "used": persisted_since(day_start) if global_cap else None},
    }


def run_cap(source) -> int | None:
    """Most jobs this run may persist. None = no cap. 0 = a quota is used up."""
    q = quota_status(source)
    limits = []
    if q["per_run"] is not None:
        limits.append(q["per_run"])
    for key in ("day", "week", "global_day"):
        cap, used = q[key]["cap"], q[key]["used"]
        if cap:
            limits.append(max(cap - used, 0))
    return min(limits) if limits else None


def record_failure(source, exc) -> None:
    """Called after a failed run. Past the retry budget the run goes to the dead-letter list."""
    try:
        if source.error_count < max(source.retry_max, 1):
            return
        row = ScraperDeadLetter.objects.filter(source=source, status="pending").first()
        if row is None:
            ScraperDeadLetter.objects.create(source=source, error=str(exc)[:2000], attempts=source.error_count)
        else:
            row.error, row.attempts = str(exc)[:2000], source.error_count
            row.save(update_fields=["error", "attempts", "updated_at"])
    except Exception:  # noqa: BLE001 - history must never break a scrape
        logger.exception("dead_letter_write_failed source=%s", getattr(source, "pk", None))


def record_run(source, *, found: int, added: int, started_at, error: str = "") -> None:
    """Run history for the legacy task path (the orchestrator path writes its own ScraperRun)."""
    try:
        ScraperRun.record(source, {"provider": source.ats_platform or "", "fetched": found, "normalized": found,
                                   "created": added, "errors": 1 if error else 0},
                          started_at=started_at, finished_at=timezone.now())
    except Exception:  # noqa: BLE001
        logger.exception("run_history_write_failed source=%s", getattr(source, "pk", None))

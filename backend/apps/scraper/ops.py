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
        run = ScraperRun.record(source, {"provider": source.ats_platform or "", "fetched": found, "normalized": found,
                                   "created": added, "errors": 1 if error else 0},
                          started_at=started_at, finished_at=timezone.now())
        check_anomalies(source, run)
    except Exception:  # noqa: BLE001
        logger.exception("run_history_write_failed source=%s", getattr(source, "pk", None))


# ---------------------------------------------------------------------------
# Task 3: alerts into admin notifications
# ---------------------------------------------------------------------------
ANOMALY_WINDOW_DAYS = 7
ANOMALY_MIN_RUNS = 3
ANOMALY_RATIO = 0.5


def _median(values: list[float]) -> float:
    vals = sorted(values)
    n = len(vals)
    mid = n // 2
    return float(vals[mid]) if n % 2 else (vals[mid - 1] + vals[mid]) / 2


def _alert(source, kind: str, severity: str, title: str, body: str) -> None:
    from apps.core.admin_notifications import raise_notification

    raise_notification(category="scraping", severity=severity, title=title[:200], body=body[:500],
                       dedupe_key=f"source:{source.pk}:{kind}", entity_ref=f"source:{source.pk}")


def check_anomalies(source, run) -> list[str]:
    """Compare one finished run with the same source's previous 7 days. Returns the alert kinds raised.

    count_anomaly: fetched is more than 50% above or below the 7-day median (needs 3 earlier runs).
    quality_drop : the direct-apply rate fell below half its 7-day median, or the run was flagged degraded.
    """
    raised: list[str] = []
    try:
        since = run.started_at - timedelta(days=ANOMALY_WINDOW_DAYS)
        prev = list(ScraperRun.objects.filter(source=source, started_at__gte=since, started_at__lt=run.started_at)
                    .exclude(pk=run.pk))
        if len(prev) >= ANOMALY_MIN_RUNS:
            med = _median([r.fetched for r in prev])
            if med > 0 and abs(run.fetched - med) / med > ANOMALY_RATIO:
                _alert(source, "count_anomaly", "warning", f"Abnormal job count: {source.name}",
                       f"Fetched {run.fetched} jobs; the 7-day median is {med:g}.")
                raised.append("count_anomaly")
            rates = [r.direct_apply_resolution_rate for r in prev if r.direct_apply_candidates]
            if rates and run.direct_apply_candidates:
                med_rate = _median(rates)
                if med_rate > 0 and run.direct_apply_resolution_rate < med_rate * ANOMALY_RATIO:
                    _alert(source, "quality_drop", "warning", f"Quality drop: {source.name}",
                           f"Direct-apply rate {run.direct_apply_resolution_rate:.0%}; the 7-day median is {med_rate:.0%}.")
                    raised.append("quality_drop")
        if run.degraded and "quality_drop" not in raised:
            _alert(source, "quality_drop", "warning", f"Quality drop: {source.name}", "The run was flagged degraded.")
            raised.append("quality_drop")
    except Exception:  # noqa: BLE001 - an alert must not break the scrape
        logger.exception("anomaly_check_failed source=%s", getattr(source, "pk", None))
    evaluate_auto_pause(source, run)
    return raised


# ---------------------------------------------------------------------------
# Auto-pause (switch `scraper_auto_pause`, default OFF)
# ---------------------------------------------------------------------------
AUTO_PAUSE_FAILED_RUNS = 3
AUTO_PAUSE_NON_DIRECT_RATIO = 0.2
AUTO_PAUSE_MIN_JOBS = 5  # a run with fewer fetched jobs is too small to judge a ratio


def auto_pause_enabled() -> bool:
    from apps.core.flags import is_enabled

    return is_enabled("scraper_auto_pause", default=False)


def _run_failed(run) -> bool:
    return run.errors > 0 and (run.created + run.updated) == 0


def _non_direct_ratio(run) -> float:
    from .pipeline.run_metrics import BLOCKED_AGGREGATOR, NOT_DIRECT_URL

    bad = sum(int((run.rejected_breakdown or {}).get(k, 0)) for k in (NOT_DIRECT_URL, BLOCKED_AGGREGATOR))
    return bad / run.fetched if run.fetched >= AUTO_PAUSE_MIN_JOBS else 0.0


def evaluate_auto_pause(source, run):
    """Pause an active source after 3 failed runs in a row, or after a run where more than 20% of the
    fetched jobs had aggregator or non-direct apply links. Writes the audit row `sources.auto_pause` and
    raises a high admin alert. Returns the reason, or None. No-op unless the switch is on."""
    try:
        if not auto_pause_enabled() or source.archived_at or not source.is_active:
            return None
        last = list(ScraperRun.objects.filter(source=source).order_by("-started_at")[:AUTO_PAUSE_FAILED_RUNS])
        if len(last) == AUTO_PAUSE_FAILED_RUNS and all(_run_failed(r) for r in last):
            reason, detail = "failed_runs", f"The last {AUTO_PAUSE_FAILED_RUNS} runs failed."
        elif _non_direct_ratio(run) > AUTO_PAUSE_NON_DIRECT_RATIO:
            reason = "non_direct_links"
            detail = f"{_non_direct_ratio(run):.0%} of {run.fetched} fetched jobs had aggregator or non-direct apply links."
        else:
            return None
        source.is_active = False
        source.save(update_fields=["is_active"])
        from apps.core.audit import record

        record(action="sources.auto_pause", target=f"source:{source.uuid}", reason=detail,
               after={"reason": reason, "run": str(run.uuid), "status": "paused"})
        _alert(source, "auto_pause", "high", f"Source paused automatically: {source.name}", detail)
        return reason
    except Exception:  # noqa: BLE001 - must never break a scrape
        logger.exception("auto_pause_failed source=%s", getattr(source, "pk", None))
        return None


def alert_structure_change(url: str, last_changed=None) -> bool:
    """A watched careers page changed (changedetection.io): tell staff which source it belongs to."""
    try:
        from apps.jobs.models import Source

        source = Source.objects.filter(url__icontains=(url or "")[:100]).first() if url else None
        if source is None:
            return False
        _alert(source, "structure_change", "high", f"Careers page changed: {source.name}",
               f"The page {url[:200]} changed ({last_changed or 'time unknown'}). Check that the connector still parses it.")
        return True
    except Exception:  # noqa: BLE001
        logger.exception("structure_alert_failed")
        return False

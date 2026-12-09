"""Forecast service (ADM-23): daily series from the ADM-10 sources, then forecast.py. Nothing is stored.

Metrics (same keys and definitions as dictionary.py / dashboards.py): signups, job_views, apply_clicks,
apply_confirmed. active_jobs is not forecast: it is a snapshot, not a daily count, so no daily history exists.
"""
from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.analytics import dashboards, forecast
from apps.events.models import EventLog

HISTORY_DAYS = 90
HORIZONS = (7, 30)
METRICS = ("signups", "job_views", "apply_clicks", "apply_confirmed")
CACHE_TTL = 300


def _events():
    # Same rule as dashboards._candidate: server-side events only.
    return EventLog.objects.filter(Q(data__origin__isnull=True) | ~Q(data__origin="client"))


def _daily(qs, field: str, first, last) -> list[int]:
    counts = {r["d"]: r["n"] for r in qs.annotate(d=TruncDate(field)).values("d").annotate(n=Count("id"))}
    days = (last - first).days + 1
    return [counts.get(first + timedelta(days=i), 0) for i in range(days)]


def series(metric: str, days: int = HISTORY_DAYS, today=None) -> tuple[list[int], object]:
    """Zero-filled daily counts for the `days` full days before today. Returns (values, first_day)."""
    if metric not in METRICS:
        raise KeyError(metric)
    today = today or timezone.localdate()
    last, first = today - timedelta(days=1), today - timedelta(days=days)  # today is partial, so left out
    if metric == "signups":
        qs = get_user_model().objects.filter(role__in=dashboards.CANDIDATE_ROLES, is_deleted=False,
                                             created_at__date__gte=first, created_at__date__lte=last)
        return _trim(_daily(qs, "created_at", first, last), first)
    ev = _events().filter(created_at__date__gte=first, created_at__date__lte=last)
    if metric == "job_views":
        ev = ev.filter(event_type="job_viewed")
    elif metric == "apply_clicks":
        ev = ev.filter(event_type="job_applied", data__source="job_apply_view")
    else:
        ev = ev.filter(event_type="job_applied", data__source="submit_application")
    return _trim(_daily(ev, "created_at", first, last), first)


def _trim(values: list[int], first):
    """Drop the empty days before the first recorded one: they are not history, only a metric that did not exist yet.
    A metric with no data at all gives an empty list, which the forecaster refuses."""
    skip = next((i for i, v in enumerate(values) if v), len(values))
    return values[skip:], first + timedelta(days=skip)


def build(horizon: int) -> dict:
    """For each metric: backtest (actual vs forecast for the last `horizon` days) and the forward forecast."""
    horizon = horizon if horizon in HORIZONS else HORIZONS[0]
    key = f"analytics:forecast:v1:{horizon}"
    hit = cache.get(key)
    if hit is not None:
        return hit
    out = []
    for m in METRICS:
        values, first = series(m)
        last = first + timedelta(days=len(values) - 1)
        fwd = forecast.forecast(values, horizon)
        back = forecast.backtest(values, horizon)
        for res, start in ((fwd, last + timedelta(days=1)), (back, last - timedelta(days=horizon - 1))):
            for row in res.get("rows", []):
                row["date"] = start + timedelta(days=row["step"] - 1)
        out.append({"metric": m, "n": len(values), "last_day": last, "forecast": fwd, "backtest": back})
    result = {"horizon": horizon, "generated_at": timezone.now().isoformat(), "metrics": out}
    cache.set(key, result, CACHE_TTL)
    return result

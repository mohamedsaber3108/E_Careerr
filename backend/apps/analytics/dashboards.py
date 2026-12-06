"""
Dashboard numbers (spec 08 task 4). Pure read queries over existing tables;
every key returned is defined in dictionary.py. Results are cached for
CACHE_TTL seconds and carry `generated_at` so the UI can show freshness.
"""
from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db.models import Count, Sum
from django.utils import timezone

from apps.analytics import dictionary
from apps.events.models import EventLog

CACHE_TTL = 300
MAX_DAYS = 365
CANDIDATE_ROLES = ("jobseeker", "user")


def clamp_days(value, default=30) -> int:
    try:
        days = int(value)
    except (TypeError, ValueError):
        return default
    return max(1, min(days, MAX_DAYS))


def _pct(num, den):
    return round(100.0 * num / den, 1) if den else None


def _candidate(since):
    User = get_user_model()
    cands = User.objects.filter(role__in=CANDIDATE_ROLES, is_deleted=False)
    ev = EventLog.objects.filter(created_at__gte=since)
    views = ev.filter(event_type="job_viewed").count()
    clicks = ev.filter(event_type="apply_clicked").count()
    return {
        "signups": cands.filter(created_at__gte=since).count(),
        "active_candidates": cands.filter(last_login__gte=since).count(),
        "job_views": views,
        "apply_clicks": clicks,
        "cv_uploads": ev.filter(event_type="cv_uploaded").count(),
        "view_to_apply_rate": _pct(clicks, views),
    }


def _company(since):
    from apps.core.models import CompanySubscription
    from apps.jobs.models import Company, Job

    User = get_user_model()
    return {
        "companies_total": Company.objects.filter(is_active=True).count(),
        "companies_verified": Company.objects.filter(is_active=True, is_verified=True).count(),
        "employer_accounts": User.objects.filter(role="employer", is_deleted=False).count(),
        "active_subscriptions": CompanySubscription.objects.filter(status__in=("active", "trial")).count(),
        "active_jobs": Job.objects.active().count(),
    }


def _scraping(since):
    from apps.scraper.models import ScraperRun

    runs = ScraperRun.objects.filter(started_at__gte=since)
    agg = runs.aggregate(f=Sum("fetched"), d=Sum("direct_apply_verified"), e=Sum("errors"))
    fetched = agg["f"] or 0
    return {
        "scraper_runs": runs.count(),
        "jobs_fetched": fetched,
        "direct_apply_verified": agg["d"] or 0,
        "run_error_rate": _pct(agg["e"] or 0, fetched),
        "degraded_runs": runs.filter(degraded=True).count(),
    }


def _revenue(since):
    from apps.payments.models import Order, Payment

    paid = Payment.objects.filter(status="succeeded", created_at__gte=since)
    by_currency = {r["currency"]: r["total"] or 0 for r in paid.values("currency").annotate(total=Sum("amount"))}
    return {
        "paid_orders": Order.objects.filter(status="paid", created_at__gte=since).count(),
        "revenue_minor": by_currency,
        "failed_payments": Payment.objects.filter(status="failed", created_at__gte=since).count(),
        "refunds": Order.objects.filter(status="refunded", updated_at__gte=since).count(),
    }


_BUILDERS = {"candidate": _candidate, "company": _company, "scraping": _scraping, "revenue": _revenue}


def build(dashboard: str, days: int) -> dict:
    if dashboard not in _BUILDERS:
        raise KeyError(dashboard)
    key = f"analytics:dash:v1:{dashboard}:{days}"
    hit = cache.get(key)
    if hit is not None:
        return hit
    now = timezone.now()
    result = {
        "dashboard": dashboard,
        "days": days,
        "generated_at": now.isoformat(),
        "metrics": _BUILDERS[dashboard](now - timedelta(days=days)),
    }
    cache.set(key, result, CACHE_TTL)
    return result


def top_events(days: int, limit: int = 10) -> list[dict]:
    since = timezone.now() - timedelta(days=days)
    rows = (EventLog.objects.filter(created_at__gte=since).values("event_type")
            .annotate(n=Count("id")).order_by("-n")[:limit])
    return [{"event": r["event_type"], "count": r["n"]} for r in rows]


def metric_keys(dashboard: str) -> set[str]:
    return {m.key for m in dictionary.METRICS if m.dashboard == dashboard}

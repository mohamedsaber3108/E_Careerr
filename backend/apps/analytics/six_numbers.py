"""The six numbers on the admin home (spec 24 R1). Read only; definitions live in dictionary.SIX.

Each number carries its sample. Under SAMPLE_FLOOR the value is None and the page says "not enough yet", because a
share of three applications says nothing. AI cost has no floor on calls, only on people.
"""
from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db.models import Exists, OuterRef, Q, Sum
from django.utils import timezone

from apps.analytics import dictionary
from apps.analytics.dashboards import CACHE_TTL, CANDIDATE_ROLES
from apps.events.models import EventLog

SAMPLE_FLOOR = 20
WINDOW_DAYS = 90
KIT_EVENTS = ("cv_tailored", "cover_letter_generated")
KIT_DAYS = 7


def _row(num, den, factor):
    enough = den >= SAMPLE_FLOOR
    return {"value": round(factor * float(num) / den, 2) if enough else None, "part": float(num), "sample": den}


def _compute(since, until) -> dict:
    from apps.employers.models import JobApplication
    from apps.intelligence.models import AIUsage
    from apps.jobs.models import TrackerCard
    from apps.payments.models_subscriptions import Subscription

    window = {"gte": since, "lt": until}

    def between(field):
        return {f"{field}__{op}": value for op, value in window.items()}

    candidates = get_user_model().objects.filter(role__in=CANDIDATE_ROLES, is_deleted=False)
    server_events = EventLog.objects.filter(Q(data__origin__isnull=True) | ~Q(data__origin="client"))

    applied = TrackerCard.objects.filter(**between("applied_at"))
    out = {"interviews_per_10": _row(applied.exclude(responded_at=None).count(), applied.count(), 10)}

    active = server_events.filter(user__in=candidates, **between("created_at")).order_by()
    out["active_who_open_a_job"] = _row(
        active.filter(event_type="job_viewed").values("user").distinct().count(),
        active.values("user").distinct().count(), 100)

    # Only accounts old enough to have had their full KIT_DAYS.
    joined = candidates.filter(created_at__gte=since, created_at__lt=until - timedelta(days=KIT_DAYS))
    kit = EventLog.objects.filter(user=OuterRef("pk"), event_type__in=KIT_EVENTS,
                                  created_at__lt=OuterRef("created_at") + timedelta(days=KIT_DAYS))
    out["signup_to_first_kit"] = _row(joined.filter(Exists(kit)).count(), joined.count(), 100)

    sent = JobApplication.objects.filter(**between("applied_at"))
    out["applications_answered"] = _row(
        sent.filter(status__in=("shortlisted", "rejected")).count(), sent.count(), 100)

    ended = Subscription.objects.filter(subject_type="user", price__amount__gt=0,
                                        **between("current_period_end"))
    later = Subscription.objects.filter(
        subject_type="user", subject_id=OuterRef("subject_id"), price__amount__gt=0,
        current_period_start__gte=OuterRef("current_period_end") - timedelta(days=1)).exclude(pk=OuterRef("pk"))
    paid = candidates.filter(orders__status="paid", **{f"orders__{k}": v for k, v in between("created_at").items()})
    active_n = candidates.filter(last_login__gte=since).count()
    out["paid_conversion"] = _row(paid.distinct().count(), active_n, 100)
    out["paid_conversion"]["renewal"] = _row(ended.filter(Exists(later)).count(), ended.count(), 100)

    usage = AIUsage.objects.filter(user__in=candidates, **between("created_at"))
    out["ai_cost_per_active"] = _row(usage.aggregate(s=Sum("cost_usd"))["s"] or 0, active_n, 1)
    return out


def build(days: int = WINDOW_DAYS) -> dict:
    """{key: {value, part, sample, previous}} for the window, and the value of the window before it."""
    key = f"analytics:six:v1:{days}"
    hit = cache.get(key)
    if hit is not None:
        return hit
    now, step = timezone.now(), timedelta(days=days)
    numbers, before = _compute(now - step, now), _compute(now - 2 * step, now - step)
    for name, row in numbers.items():
        row["previous"] = before[name]["value"]
    # last_login keeps only the latest sign-in, so the earlier window cannot be compared for these two.
    for name in ("paid_conversion", "ai_cost_per_active"):
        numbers[name]["previous"] = None
    result = {"days": days, "generated_at": now.isoformat(), "numbers": numbers}
    cache.set(key, result, CACHE_TTL)
    return result


def shown(metric, row) -> str | None:
    """The value as text, or None when the sample is under the floor."""
    if row["value"] is None:
        return None
    return {"per10": f"{row['value']:g}", "pct": f"{row['value']:g}%", "usd": f"${row['value']:.2f}"}[metric.unit]


METRICS = dictionary.SIX

"""Unused AI credits carried into the next month, for plans that include `credits_rollover`.

Order of use: carried credits, then the plan, then add-ons. So only unused PLAN credits carry over, up to the plan's
cap, and carried credits end with the month they were given for. Each carry is one Grant row, so staff can see and
revoke it. Nothing runs while the `credits_rollover` switch is off.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta

from django.utils import timezone

from apps.core import flags

from .entitlements import LIVE_STATUSES, billing_today, billing_tz, period_start
from .models import Grant, PlanFeature, Subscription, UsageCounter

KEY = "credits_rollover"


def carry(plan_credits: int, used: int, carried_in: int, cap: int) -> int:
    """Credits to carry into the next month. An unlimited plan carries nothing: there is nothing to run out of."""
    if plan_credits <= 0 or cap <= 0:
        return 0
    from_plan = max(0, used - max(0, carried_in))
    return min(cap, max(0, plan_credits - from_plan))


def _month_end(first) -> datetime:
    nxt = (first + timedelta(days=32)).replace(day=1)
    return datetime.combine(nxt, time.min, tzinfo=billing_tz())


def run(today=None) -> int:
    """Give this month's carried credits. Safe to run every day: one grant per person and month."""
    if not flags.is_enabled(KEY, default=False):
        return 0
    this = period_start("month", today or billing_today())
    last = (this - timedelta(days=1)).replace(day=1)
    tag, last_tag = this.isoformat(), last.isoformat()
    cells = {(c.plan_id, c.feature.key): c.value_json
             for c in PlanFeature.objects.filter(feature__key__in=(KEY, "ai_credits")).select_related("feature")}
    plans = [pid for (pid, key), v in cells.items() if key == KEY and isinstance(v, int) and v > 0]
    grants = Grant.objects.filter(kind=Grant.Kind.AI_CREDITS)
    given = 0
    month_start = datetime.combine(this, time.min, tzinfo=billing_tz())
    for sub in Subscription.objects.filter(plan_id__in=plans, status__in=LIVE_STATUSES,
                                           created_at__lt=month_start).iterator():
        if sub.current_period_end and sub.current_period_end <= timezone.now():
            continue
        mine = grants.filter(target_type=sub.subject_type, target_id=sub.subject_id)
        if mine.filter(payload_json__rollover=tag).exists():
            continue
        carried_in = sum(int(g.payload_json.get("amount", 0))
                         for g in mine.filter(payload_json__rollover=last_tag, revoked_at__isnull=True))
        used = UsageCounter.objects.filter(subject_type=sub.subject_type, subject_id=sub.subject_id,
                                           feature__key="ai_credits", period_start=last) \
            .values_list("used", flat=True).first() or 0
        amount = carry(int(cells.get((sub.plan_id, "ai_credits")) or 0), used, carried_in, cells[(sub.plan_id, KEY)])
        if amount <= 0:
            continue
        Grant.objects.create(target_type=sub.subject_type, target_id=sub.subject_id, kind=Grant.Kind.AI_CREDITS,
                             payload_json={"amount": amount, "rollover": tag}, expires_at=_month_end(this),
                             reason=f"Unused credits carried over from {last:%Y-%m}")
        given += 1
    return given

"""Monthly AI budgets with a hard stop. Spend is summed from AIUsage; the sum is cached for 30 seconds.

Alerts (spec 01b): when this month's spend passes 80% and 100% of a budget, and when today's spend passes 80%
and 100% of the daily limit (the budget's own `daily_limit_usd`, or else its daily share: monthly limit / days
in the month), ONE admin alert is raised for each threshold and period, not one per call. The hard stop applies
to the monthly limit and, when one is set, to the daily limit.

General stop message: LIMIT_NOTE (EN/AR). Plan and user-daily messages live in gateway/limits.py.
"""
from __future__ import annotations

from decimal import Decimal

from django.core.cache import cache
from django.db.models import Sum
from django.utils import timezone

from .errors import AIBudgetExceeded
import logging

logger = logging.getLogger(__name__)

TTL = 30
THRESHOLDS = (80, 100)
LIMIT_NOTE = {
    "en": "AI limit reached: the AI budget for this period is used up, so this answer comes from the knowledge base.\n",
    "ar": "تم بلوغ حد الذكاء الاصطناعي: نفدت ميزانية هذه الفترة، لذا هذه الإجابة من قاعدة المعرفة.\n",
}


def _month_start():
    now = timezone.now()
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def month_spend(feature: str | None = None) -> Decimal:
    from apps.intelligence.models import AIUsage

    key = f"ai:spend:{_month_start():%Y%m}:{feature or '*'}"
    hit = cache.get(key)
    if hit is not None:
        return Decimal(hit)
    qs = AIUsage.objects.filter(created_at__gte=_month_start())
    if feature:
        qs = qs.filter(feature=feature)
    total = qs.aggregate(t=Sum("cost_usd"))["t"] or Decimal("0")
    cache.set(key, str(total), TTL)
    return total


def _day_start():
    return timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)


def day_spend(feature: str | None = None) -> Decimal:
    from apps.intelligence.models import AIUsage

    key = f"ai:spend:day:{_day_start():%Y%m%d}:{feature or '*'}"
    hit = cache.get(key)
    if hit is not None:
        return Decimal(hit)
    qs = AIUsage.objects.filter(created_at__gte=_day_start())
    if feature:
        qs = qs.filter(feature=feature)
    total = qs.aggregate(t=Sum("cost_usd"))["t"] or Decimal("0")
    cache.set(key, str(total), TTL)
    return total


def daily_share(budget) -> Decimal:
    """The daily limit used for alerts: the budget's own daily limit, else the monthly limit's daily share."""
    import calendar

    if getattr(budget, "daily_limit_usd", None) is not None:
        return Decimal(budget.daily_limit_usd)
    now = timezone.now()
    return (Decimal(budget.monthly_limit_usd) / calendar.monthrange(now.year, now.month)[1]).quantize(Decimal("0.0001"))


def _alert_once(budget, period: str, threshold: int, spent: Decimal, limit: Decimal) -> None:
    """One alert per budget, period (this month or today) and threshold. Later calls do not touch it."""
    label = "global" if budget.scope == "global" else budget.feature_key
    stamp = f"{_month_start():%Y%m}" if period == "month" else f"{_day_start():%Y%m%d}"
    key = f"ai:budget:{label}:{period}:{threshold}:{stamp}"
    if not cache.add(key, 1, 60 * 60 * 26):  # this worker or another already raised it
        return
    try:
        from apps.core.admin_notifications import raise_notification
        from apps.core.models import AdminNotification

        if AdminNotification.objects.filter(dedupe_key=key).exists():
            return
        what = "this month's" if period == "month" else (
            "today's" if budget.daily_limit_usd is not None else "today's share of the")
        raise_notification(
            category="ai", severity="high" if threshold >= 100 else "warning",
            title=f"AI spend reached {threshold}% of {what} {label} budget",
            body=f"Spent {spent:.4f} USD of {limit:.4f} USD ({period})."
                 + (" Calls are paused for people; they get the knowledge-base answer."
                    if threshold >= 100 and budget.hard_stop and (period == "month" or budget.daily_limit_usd is not None)
                    else ""),
            dedupe_key=key, entity_ref=f"budget:{label}",
        )
    except Exception:
        cache.delete(key)  # try again on the next call rather than losing the alert


def _alerts(budget, spent_month: Decimal, spent_day: Decimal) -> None:
    for period, spent, limit in (("month", spent_month, Decimal(budget.monthly_limit_usd)),
                                 ("day", spent_day, daily_share(budget))):
        if limit <= 0:
            continue
        pct = spent * 100 / limit
        for t in THRESHOLDS:
            if pct >= t:
                _alert_once(budget, period, t, spent, limit)


def reached(feature: str, user_id: int | None = None) -> bool:
    """True when a hard-stop budget covering `feature` or this user's plan/daily limit is used up."""
    try:
        check(feature)
    except AIBudgetExceeded:
        return True
    if user_id:
        from .limits import hit_for

        return hit_for(user_id) is not None
    return False


def forget() -> None:
    """Called after a budget changes so the new limit applies at once."""
    from django.core.cache import cache as c

    try:
        c.delete_many([f"ai:spend:{_month_start():%Y%m}:*"])
    except Exception:
        logger.warning("budget.forget: suppressed error", exc_info=True)


def check(feature: str) -> None:
    """Raise AIBudgetExceeded when a hard-stop budget (global or for this feature) is used up."""
    from apps.intelligence.models import AIBudget

    stop = None
    for b in AIBudget.objects.filter(scope="global") | AIBudget.objects.filter(scope="feature", feature_key=feature):
        scope_feature = None if b.scope == "global" else b.feature_key
        spent = month_spend(scope_feature)
        spent_today = day_spend(scope_feature)
        _alerts(b, spent, spent_today)
        label = b.scope if b.scope == "global" else b.feature_key
        if b.hard_stop and stop is None:
            if spent >= b.monthly_limit_usd:
                stop = AIBudgetExceeded(label, str(b.monthly_limit_usd))
            elif b.daily_limit_usd is not None and spent_today >= b.daily_limit_usd:
                stop = AIBudgetExceeded(f"{label}:day", str(b.daily_limit_usd))
    if stop is not None:
        raise stop

"""Monthly AI budgets with a hard stop. Spend is summed from AIUsage; the sum is cached for 30 seconds."""
from __future__ import annotations

from decimal import Decimal

from django.core.cache import cache
from django.db.models import Sum
from django.utils import timezone

from .errors import AIBudgetExceeded

TTL = 30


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


def forget() -> None:
    """Called after a budget changes so the new limit applies at once."""
    from django.core.cache import cache as c

    try:
        c.delete_many([f"ai:spend:{_month_start():%Y%m}:*"])
    except Exception:
        pass


def check(feature: str) -> None:
    """Raise AIBudgetExceeded when a hard-stop budget (global or for this feature) is used up."""
    from apps.intelligence.models import AIBudget

    for b in AIBudget.objects.filter(hard_stop=True).filter(
        scope="global"
    ) | AIBudget.objects.filter(hard_stop=True, scope="feature", feature_key=feature):
        spent = month_spend(None if b.scope == "global" else b.feature_key)
        if spent >= b.monthly_limit_usd:
            raise AIBudgetExceeded(b.scope if b.scope == "global" else b.feature_key, str(b.monthly_limit_usd))

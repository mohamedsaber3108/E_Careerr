"""Spec 13 R2: the AI cost centre's numbers.

`rebuild_day` turns one day of AIUsage rows into AICostDaily rows (one per user, plan, feature, task and model).
`breakdown` reads AICostDaily for a date range. Days are UTC calendar days, like the budget code.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from decimal import Decimal, InvalidOperation

from django.db import connection, transaction
from django.db.models import Count, Sum

logger = logging.getLogger(__name__)
TOP = 20


def _bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, tzinfo=dt_timezone.utc)
    return start, start + timedelta(days=1)


def _plan_slugs(user_ids) -> dict[int, str]:
    """Plan slug per user, from the entitlement engine (company plan first). Empty when unknown."""
    from django.contrib.auth import get_user_model

    from apps.payments import entitlements

    out: dict[int, str] = {}
    for user in get_user_model().objects.filter(pk__in=list(user_ids)):
        slug = ""
        try:
            for subject in entitlements.subjects_for_user(user):
                plan = entitlements.plan_for(subject)
                if plan is not None:
                    slug = plan.slug
                    break
        except Exception:
            logger.warning("ai_cost_plan_lookup_failed user=%s", user.pk, exc_info=True)
        out[user.pk] = slug
    return out


def rebuild_day(day: date) -> int:
    """Replace AICostDaily rows for `day` from AIUsage. Returns the number of rows written. Safe to rerun."""
    from .models import AICostDaily, AIUsage

    start, end = _bounds(day)
    groups = list(
        AIUsage.objects.filter(created_at__gte=start, created_at__lt=end)
        .values("user_id", "feature", "task", "model_id")
        .annotate(calls=Count("id"), tokens_in=Sum("tokens_in"), tokens_out=Sum("tokens_out"),
                  cache_read=Sum("cache_read_tokens"), cache_write=Sum("cache_write_tokens"), cost=Sum("cost_usd"))
    )
    plans = _plan_slugs({g["user_id"] for g in groups if g["user_id"]})
    rows = [AICostDaily(
        day=day, user_id=g["user_id"], plan=plans.get(g["user_id"], "") if g["user_id"] else "",
        feature=g["feature"] or "", task=g["task"] or "", model_id=g["model_id"] or "", calls=g["calls"] or 0,
        tokens_in=g["tokens_in"] or 0, tokens_out=g["tokens_out"] or 0, cache_read_tokens=g["cache_read"] or 0,
        cache_write_tokens=g["cache_write"] or 0, cost_usd=g["cost"] or Decimal(0),
    ) for g in groups]
    with transaction.atomic():
        if connection.vendor == "postgresql":
            # one rebuild per day at a time: a manual run during the hourly one cannot insert the day twice
            with connection.cursor() as cur:
                cur.execute("SELECT pg_advisory_xact_lock(%s, %s)", [1313, day.toordinal()])
        AICostDaily.objects.filter(day=day).delete()  # derived rows only; AIUsage is untouched
        AICostDaily.objects.bulk_create(rows)
    return len(rows)


def plan_margin(since: date, until: date) -> list[dict]:
    """Estimated margin per plan: subscription price x paying users seen in the range, minus AI cost.

    Revenue is an ESTIMATE (active monthly or yearly price of the plan x distinct users with AI use,
    scaled to the number of days). The margin is None when the price or the EGP-per-USD rate is unknown.
    """
    from django.conf import settings
    from django.db.models import Count as _Count

    from apps.payments.models_catalogue import PlanPrice

    from .models import AICostDaily

    days = max((until - since).days + 1, 1)
    try:
        rate = Decimal(str(getattr(settings, "AI_COST_EGP_PER_USD", 0) or 0))
        rate = rate if rate.is_finite() and rate > 0 else Decimal(0)
    except (InvalidOperation, TypeError, ValueError):
        rate = Decimal(0)
    rows = list(AICostDaily.objects.filter(day__gte=since, day__lte=until).exclude(plan="")
                .values("plan").annotate(cost=Sum("cost_usd"), users=_Count("user_id", distinct=True)).order_by("plan"))
    # one query for all prices; the cheapest monthly equivalent wins (yearly price / 12)
    prices: dict[str, object] = {}
    for p in PlanPrice.objects.filter(plan__slug__in=[r["plan"] for r in rows], is_active=True,
                                      valid_to__isnull=True, interval__in=["month", "year"]).select_related("plan"):
        # Amounts of two currencies are never compared: the Egyptian price wins when a plan has both.
        key = (p.currency != "EGP", Decimal(p.amount) / (12 if p.interval == "year" else 1))
        if p.plan.slug not in prices or key < prices[p.plan.slug][0]:
            prices[p.plan.slug] = (key, p)
    out = []
    for r in rows:
        cost = r["cost"] or Decimal(0)
        item = {"plan": r["plan"], "users": r["users"], "cost_usd": cost, "currency": "", "revenue": None,
                "margin": None, "margin_pct": None}
        found = prices.get(r["plan"])
        pkg = found[1] if found else None
        try:
            if pkg is not None and pkg.amount > 0:
                monthly = Decimal(pkg.amount) / 100 / (12 if pkg.interval == "year" else 1)
                revenue = (monthly * r["users"] * Decimal(days) / Decimal(30)).quantize(Decimal("0.01"))
                cost_in_cur = cost if pkg.currency == "USD" else (cost * rate if rate > 0 else None)
                item.update(currency=pkg.currency, revenue=revenue)
                if cost_in_cur is not None and revenue > 0:
                    item["margin"] = (revenue - cost_in_cur).quantize(Decimal("0.01"))
                    item["margin_pct"] = ((revenue - cost_in_cur) / revenue * 100).quantize(Decimal("0.1"))
        except (InvalidOperation, TypeError, ValueError):
            logger.warning("ai_plan_margin_failed plan=%s", r["plan"], exc_info=True)
            item.update(currency="", revenue=None, margin=None, margin_pct=None)
        out.append(item)
    return out


def breakdown(since: date, until: date) -> dict:
    """Totals and the cost per user (top 20), feature, task, model and plan for [since, until]."""
    from .models import AICostDaily

    qs = AICostDaily.objects.filter(day__gte=since, day__lte=until)
    agg = dict(calls=Sum("calls"), tokens_in=Sum("tokens_in"), tokens_out=Sum("tokens_out"),
               cache_read=Sum("cache_read_tokens"), cost=Sum("cost_usd"))

    def by(field, limit=None):
        rows = qs.values(field).annotate(**agg).order_by("-cost", field)
        return list(rows[:limit] if limit else rows)

    users = by("user_id", TOP)
    totals = qs.aggregate(**agg)
    return {"since": since, "until": until, "totals": {k: v or 0 for k, v in totals.items()},
            "by_user": users, "by_feature": by("feature"), "by_task": by("task"), "by_model": by("model_id"),
            "by_plan": by("plan"), "built_days": qs.values("day").distinct().count()}

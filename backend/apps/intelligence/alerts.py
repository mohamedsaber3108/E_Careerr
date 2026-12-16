"""Spec 13 R7: AI cost alerts for the admin notification centre (and e-mail, for severity "high").

Budget alerts at 80 and 100 percent already exist in gateway/budget.py. This module adds two more:

  anomaly  today's spend (summed live from AIUsage) is at least `anomaly_multiplier` times the average of the last
           7 days that have a cost-centre row AND at least `anomaly_min_usd`. Needs 3 built days of history;
           with less, nothing is raised (a new site has no normal yet). One alert per UTC day.
  margin   a plan's estimated margin over the last 30 full days is below `margin_alert_pct` percent. The margin is
           the cost centre's ESTIMATE (plan price x users minus AI cost); a plan whose price or the EGP-per-USD rate
           is unknown has no margin and raises nothing. One alert per plan and month.

The three numbers are on the AI Model & API Key page (AIGatewayConfig), changed with a reason and written to the
audit log. Both alerts are "high", which the notification centre also sends by e-mail to the assignee and the
on-call contacts. Nothing here changes spend or a limit: it only tells people.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

logger = logging.getLogger(__name__)

BASELINE_DAYS = 7
MIN_BASELINE_DAYS = 3
MARGIN_DAYS = 30


def thresholds() -> dict:
    """The admin's numbers, or the defaults when the config row does not exist yet (this never creates it)."""
    from .models import AIGatewayConfig

    cfg = AIGatewayConfig.objects.first() or AIGatewayConfig()  # an unsaved row holds the model defaults
    return {
        "multiplier": Decimal(cfg.anomaly_multiplier),
        "min_usd": Decimal(cfg.anomaly_min_usd),
        "margin_pct": Decimal(cfg.margin_alert_pct),
    }


def _raise(**kwargs):
    """Raise one "high" alert. A row an admin already resolved stays resolved: no new row, no new e-mail."""
    from apps.core.admin_notifications import raise_notification
    from apps.core.models import AdminNotification

    if AdminNotification.objects.filter(dedupe_key=kwargs["dedupe_key"][:200], status="resolved").exists():
        return None
    return raise_notification(category="ai", severity="high", **kwargs)


def _costs_path() -> str:
    from django.urls import NoReverseMatch, reverse

    try:
        return reverse("admin:ai_costs")
    except NoReverseMatch:
        return "the AI cost centre in the admin"


def _feature_label(key: str) -> str:
    """A readable name for a feature key: 'rashid_chat' -> 'Rashid chat'. Unknown or empty keys stay readable."""
    return (key or "unknown").replace("_", " ").strip().capitalize()


def check_anomaly(now=None) -> bool:
    """Raise one alert for today when spend is far above the recent normal. True when an alert was raised."""
    from .models import AICostDaily, AIUsage

    now = now or timezone.now()
    today = now.date()
    limits = thresholds()
    if limits["multiplier"] <= 0:
        return False
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    spent = AIUsage.objects.filter(created_at__gte=start).aggregate(t=Sum("cost_usd"))["t"] or Decimal(0)
    days = list(AICostDaily.objects.filter(day__gte=today - timedelta(days=BASELINE_DAYS), day__lt=today)
                .values("day").annotate(cost=Sum("cost_usd")))
    if len(days) < MIN_BASELINE_DAYS:
        return False
    average = sum((d["cost"] or Decimal(0) for d in days), Decimal(0)) / len(days)
    threshold = max(limits["multiplier"] * average, limits["min_usd"])
    if spent <= 0 or spent < threshold:
        return False
    top = list(AIUsage.objects.filter(created_at__gte=start).values("feature")
               .annotate(cost=Sum("cost_usd")).order_by("-cost")[:3])
    where = ", ".join(f"{_feature_label(t['feature'])} {Decimal(t['cost'] or 0):.2f}" for t in top)
    row = _raise(
        title=f"AI spend today is {spent:.2f} USD, about {spent / average:.1f}x the recent daily average"
        if average > 0 else f"AI spend today is {spent:.2f} USD after days with almost no spend",
        body=f"Average of the last {len(days)} days: {average:.2f} USD. Alert level: {threshold:.2f} USD "
             f"({limits['multiplier']}x the average, at least {limits['min_usd']} USD). "
             f"Top features today (USD): {where}. Today means the UTC day. "
             f"Users and models behind it: {_costs_path()}",
        dedupe_key=f"ai:anomaly:{today:%Y%m%d}", entity_ref="ai-cost:anomaly",
    )
    return row is not None


def check_margins(now=None) -> int:
    """One alert per plan whose estimated margin is under the admin's percentage. Returns how many were raised."""
    from .costs import plan_margin

    now = now or timezone.now()
    limit = thresholds()["margin_pct"]
    if limit <= 0:
        return 0
    until = now.date() - timedelta(days=1)
    since = until - timedelta(days=MARGIN_DAYS - 1)
    raised = 0
    for item in plan_margin(since, until):
        pct = item.get("margin_pct")
        if pct is None or pct >= limit:
            continue
        row = _raise(
            title=f"AI margin on plan {item['plan']} is {pct}% (alert below {limit}%)",
            body=f"Estimate for {since} to {until}: revenue {item['revenue']} {item['currency']}, AI cost "
                 f"{Decimal(item['cost_usd']):.2f} USD, {item['users']} users, "
                 f"margin {item['margin']} {item['currency']}. "
                 "This is an estimate from the plan price and the EGP-per-USD rate, not accounting. "
                 f"Details: {_costs_path()}",
            dedupe_key=f"ai:margin:{item['plan']}:{now:%Y%m}", entity_ref=f"plan:{item['plan']}",
        )
        raised += 1 if row is not None else 0
    return raised


def run(now=None, anomaly: bool = True, margins: bool = True) -> dict:
    """The chosen checks. One failing never stops the other. The anomaly check runs hourly (it reads today's live
    spend); the margin check looks at 30 days and its alert is monthly, so it runs once a day."""
    out = {"anomaly": False, "margins": 0}
    for name, wanted, check in (("anomaly", anomaly, check_anomaly), ("margins", margins, check_margins)):
        if not wanted:
            continue
        try:
            out[name] = check(now)
        except Exception:
            logger.exception("ai_cost_alert_failed check=%s", name)
    return out

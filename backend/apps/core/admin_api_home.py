"""P01: console home tiles, GET /admin-api/home/.

One call returns live counts for the tiles the signed-in staff member may see. Each tile needs its own catalogue
permission (checked here, the screen only hides what the server did not send). The counts are the same for everybody,
so the answer is cached for 60 seconds per set of tile permissions, never per user.
Switch `admin_home_tiles` (on when no row exists).
"""
from __future__ import annotations

import hashlib
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db.models import Sum
from django.utils import timezone
from rest_framework.views import APIView

from apps.core import rbac
from apps.core.admin_ops_views import IsStaff
from apps.core.flags import FeatureEnabled
from apps.core.role_views import _ok

CACHE_SECONDS = 60
FLAG = "admin_home_tiles"


def _users():
    since = timezone.now() - timedelta(days=7)
    qs = get_user_model().objects.all()
    return {"total": qs.count(), "new_7d": qs.filter(date_joined__gte=since).count()}


def _jobs():
    from apps.jobs.models import Job

    listed = Job.objects.visible().exclude(is_expired=True)
    verified = listed.filter(apply_url_verified=True, direct_apply_url__isnull=False).exclude(direct_apply_url="")
    total, ok = listed.count(), verified.count()
    return {"active": total, "verified_direct": ok, "verified_pct": round(100 * ok / total, 1) if total else None}


def _sources():
    from apps.jobs.models import Source

    qs = Source.objects.all()
    return {
        "active": qs.filter(is_active=True).count(),
        "paused": qs.filter(is_active=False).count(),
        "failing": qs.filter(is_active=True, last_run_status="failed").count(),
    }


def _alerts():
    from apps.core.models import AdminNotification

    open_qs = AdminNotification.objects.filter(status="open")
    return {"open": open_qs.count(), "critical": open_qs.filter(severity="critical").count()}


def _ai():
    from apps.intelligence.models import AIBudget, AIUsage

    now = timezone.now()
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month = day.replace(day=1)
    today = AIUsage.objects.filter(created_at__gte=day).aggregate(s=Sum("cost_usd"))["s"] or 0
    spent = AIUsage.objects.filter(created_at__gte=month).aggregate(s=Sum("cost_usd"))["s"] or 0
    budget = AIBudget.objects.filter(scope="global").values_list("monthly_limit_usd", flat=True).first()
    return {"today_usd": float(today), "month_usd": float(spent),
            "monthly_budget_usd": float(budget) if budget is not None else None}


def _day_start():
    return timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)  # UTC day, like the AI cost code


def _activity():
    """Spec 13 R1: active users and sign-ups, today and over 30 days (UTC)."""
    users = get_user_model().objects
    day, since = _day_start(), timezone.now() - timedelta(days=30)
    return {"active_today": users.filter(last_login__gte=day).count(),
            "active_30d": users.filter(last_login__gte=since).count(),
            "signups_today": users.filter(date_joined__gte=day).count(),
            "signups_30d": users.filter(date_joined__gte=since).count()}


def _applies():
    """Spec 13 R1: Apply clicks (direct = opened the employer's page; quick = the extension filled the form)."""
    from apps.jobs.models import ApplyClick

    day, since = _day_start(), timezone.now() - timedelta(days=30)
    last30 = ApplyClick.objects.filter(clicked_at__gte=since)
    return {"today": ApplyClick.objects.filter(clicked_at__gte=day).count(),
            "direct_30d": last30.filter(channel="external").count(),
            "quick_30d": last30.filter(channel="assisted").count(),
            "finished_30d": last30.filter(outcome="finished").count()}


def _ai_cost():
    """Spec 13 R1: AI cost over 30 days and the estimated margin per currency, from the cost centre's own tables."""
    from decimal import Decimal

    from apps.intelligence import costs
    from apps.intelligence.models import AICostDaily

    until = timezone.now().date() - timedelta(days=1)  # 30 full days: the same window as the margin alert
    since = until - timedelta(days=29)
    cost = AICostDaily.objects.filter(day__gte=since, day__lte=until).aggregate(s=Sum("cost_usd"))["s"] or 0
    margin: dict[str, float] = {}
    unknown = 0
    for row in costs.plan_margin(since, until):
        if row["margin"] is None:
            unknown += 1
        else:
            margin[row["currency"]] = margin.get(row["currency"], 0.0) + float(Decimal(row["margin"]))
    return {"cost_30d_usd": float(cost), "margin": margin, "plans_without_margin": unknown}


def _payments():
    return {"enabled": bool(getattr(settings, "PAYMENTS_ENABLED", False))}


def _approvals():
    from apps.core.models import ApprovalRequest

    return {"pending": ApprovalRequest.objects.filter(status="pending", expires_at__gt=timezone.now()).count()}


def _issues():
    from apps.monitoring.models import Issue

    open_qs = Issue.objects.filter(status="open")
    return {"open": open_qs.count(), "critical": open_qs.filter(severity="critical").count()}


def _revenue():
    from apps.payments.analytics import home_revenue_tile

    return home_revenue_tile()


# tile key -> (permission code, builder, console module that the tile links to)
TILES = {
    "users": ("users.view", _users, "users"),
    "activity": ("users.view", _activity, "users"),
    "applies": ("users.view", _applies, "users"),  # user behaviour: job moderators do not see it
    "ai_cost": ("ai.config", _ai_cost, "ai"),
    "jobs": ("jobs.moderate", _jobs, "jobs"),
    "sources": ("sources.view", _sources, "sources"),
    "alerts": ("system.health", _alerts, "notifications"),
    "ai": ("ai.config", _ai, "ai"),
    "payments": ("finance.view", _payments, "pricing"),
    "approvals": ("approvals.decide", _approvals, "approvals"),
    "issues": ("system.health", _issues, "issues"),
    "revenue": ("finance.view", _revenue, "pricing"),
}


def build_tiles(allowed: set[str]) -> dict:
    keys = sorted(k for k, (perm, _b, _m) in TILES.items() if perm in allowed)
    cache_key = "admin_home:" + hashlib.sha1(",".join(keys).encode()).hexdigest()[:16]
    data = cache.get(cache_key)
    if data is None:
        data = {}
        for k in keys:
            try:
                data[k] = {**TILES[k][1](), "module": TILES[k][2]}
            except Exception:  # one broken tile must not blank the screen
                data[k] = {"error": True, "module": TILES[k][2]}
        cache.set(cache_key, data, CACHE_SECONDS)
    return data


class HomeTilesView(APIView):
    permission_classes = [FeatureEnabled(FLAG, default=True), IsStaff]

    def get(self, request):
        return _ok({"tiles": build_tiles(rbac.user_permissions(request.user)), "generated_at": timezone.now().isoformat()})

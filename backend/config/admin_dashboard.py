"""
Admin home dashboard for django-unfold (templates/admin/index.html).

Every number comes from the same services the old console home used (apps/core/admin_api_home.py: users, jobs and
direct-apply health, sources, staff alerts, AI spend, approvals, issues, revenue) plus the open incident count.
A card is shown only when the signed-in staff member holds the permission that tile needs, and each card links to
the screen that explains the number. No figure is typed in here.
"""
from django.urls import NoReverseMatch, reverse
from django.utils.translation import gettext_lazy as _


def _link(name: str) -> str:
    try:
        return reverse(name)
    except NoReverseMatch:
        return ""


def _money(minor) -> str:
    try:
        return f"{int(minor) / 100:,.2f}"
    except (TypeError, ValueError):
        return "-"


def _cards(request, allowed: set[str]) -> list[dict]:
    """KPI cards for the home page. Each: title, value, sub (a short line), icon, link, tone."""
    from apps.core.admin_api_home import build_tiles

    tiles = build_tiles(allowed)
    cards: list[dict] = []

    def add(key, title, icon, link, value, sub="", tone="neutral"):
        if key in tiles:
            if tiles[key].get("error"):
                cards.append({"title": title, "value": "-", "sub": _("Could not load"), "icon": icon,
                              "link": link, "tone": "warn"})
            else:
                cards.append({"title": title, "value": value(tiles[key]) if callable(value) else value,
                              "sub": sub(tiles[key]) if callable(sub) else sub, "icon": icon, "link": link,
                              "tone": tone(tiles[key]) if callable(tone) else tone})

    add("users", _("Users"), "group", _link("admin:accounts_user_changelist"),
        lambda t: t["total"], lambda t: _("%(n)s joined in the last 7 days") % {"n": t["new_7d"]})
    add("jobs", _("Jobs and direct-apply health"), "work", _link("admin:jobs_job_changelist"),
        lambda t: t["active"],
        lambda t: (_("%(ok)s with a verified direct link (%(pct)s%%)") % {"ok": t["verified_direct"], "pct": t["verified_pct"]}
                   if t["verified_pct"] is not None else _("No active jobs")),
        lambda t: "good" if (t["verified_pct"] or 0) >= 80 else "warn")
    add("approvals", _("Pending approvals"), "approval", _link("admin:ops_approvals"),
        lambda t: t["pending"], _("Waiting for a second person"),
        lambda t: "warn" if t["pending"] else "good")
    add("sources", _("Sources health"), "source", _link("admin:jobs_source_changelist"),
        lambda t: t["active"],
        lambda t: _("%(f)s failing, %(p)s paused") % {"f": t["failing"], "p": t["paused"]},
        lambda t: "bad" if t["failing"] else "good")
    add("revenue", _("Revenue, last 30 days (EGP)"), "payments", _link("admin:payments_order_changelist"),
        lambda t: _money(t.get("net_30d")),
        lambda t: _("%(o)s paid orders, %(s)s active subscriptions") % {
            "o": t.get("paid_orders_30d", 0), "s": t.get("active_subscriptions", 0)},
        lambda t: "warn" if t.get("reconciliation_alert_open") else "neutral")
    add("alerts", _("Open staff alerts"), "notifications_active", _link("admin:ops_notifications"),
        lambda t: t["open"], lambda t: _("%(n)s critical") % {"n": t["critical"]},
        lambda t: "bad" if t["critical"] else ("warn" if t["open"] else "good"))
    add("issues", _("Open issues"), "bug_report", _link("admin:monitoring_issue_changelist"),
        lambda t: t["open"], lambda t: _("%(n)s critical") % {"n": t["critical"]},
        lambda t: "bad" if t["critical"] else ("warn" if t["open"] else "good"))
    add("ai", _("AI spend this month (USD)"), "smart_toy", _link("admin:intelligence_aibudget_changelist"),
        lambda t: f"{t['month_usd']:.2f}",
        lambda t: (_("Budget %(b)s, today %(d)s") % {"b": f"{t['monthly_budget_usd']:.2f}", "d": f"{t['today_usd']:.2f}"}
                   if t["monthly_budget_usd"] is not None else _("Today %(d)s") % {"d": f"{t['today_usd']:.2f}"}))
    if "system.health" in allowed:
        from apps.monitoring.models import Incident

        open_inc = Incident.objects.exclude(status="resolved")
        crit = open_inc.filter(severity__in=("high", "critical")).count()
        cards.append({"title": _("Open incidents"), "value": open_inc.count(),
                      "sub": _("%(n)s high or critical") % {"n": crit}, "icon": "emergency_home",
                      "link": _link("admin:monitoring_incident_changelist"),
                      "tone": "bad" if crit else ("warn" if open_inc.exists() else "good")})
    return cards


def dashboard_callback(request, context):
    """Adds `cards` (KPIs with links) to the admin home context."""
    from apps.core import rbac

    allowed = rbac.user_permissions(request.user)
    context.update({
        "cards": _cards(request, allowed),
        "quick_links": [l for l in (
            ("approvals.decide", _("Approvals queue"), _link("admin:ops_approvals")),
            ("notifications.manage", _("Staff alerts"), _link("admin:ops_notifications")),
            ("system.health", _("System health"), _link("admin:ops_health")),
            ("roles.view", _("Roles"), _link("admin:ops_roles")),
            ("audit.view", _("Audit log"), _link("admin:core_auditevent_changelist")),
        ) if l[0] in allowed and l[2]],
    })
    return context


def environment_callback(request):
    """
    Display environment badge in admin header.
    """
    import os
    env = os.getenv('DJANGO_ENV', 'development')

    # Unfold reads (label, style); a dict rendered an empty grey pill.
    return {
        "development": (_("Development"), "info"),
        "staging": (_("Staging"), "warning"),
        "production": (_("Production"), "danger"),
    }.get(env, (env.title(), "info"))

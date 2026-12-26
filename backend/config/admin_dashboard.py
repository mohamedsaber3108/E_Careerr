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
    # "signed in" is what last_login measures: it changes when a person logs in, not when a token is refreshed
    add("activity", _("Users: today and last 30 days (UTC)"), "diversity_3", _link("admin:accounts_user_changelist"),
        lambda t: _("%(a)s signed in today, %(s)s new today") % {"a": t["active_today"], "s": t["signups_today"]},
        lambda t: _("%(a)s signed in and %(s)s new in 30 days") % {"a": t["active_30d"], "s": t["signups_30d"]})
    add("applies", _("Apply clicks, last 30 days"), "send", _link("admin:accounts_user_changelist"),
        lambda t: _("%(d)s direct applies, %(q)s quick applies") % {"d": t["direct_30d"], "q": t["quick_30d"]},
        lambda t: _("%(t)s today, %(f)s confirmed as finished") % {"t": t["today"], "f": t["finished_30d"]})
    add("ai_cost", _("AI cost and margin, last 30 days"), "savings", _link("admin:ai_costs"),
        lambda t: f"{t['cost_30d_usd']:.2f} USD",
        lambda t: (_("Estimated margin %(m)s") % {"m": ", ".join(f"{v:,.2f} {c}" for c, v in t["margin"].items())}
                   if t["margin"] else _("Margin unknown: set plan prices and the dollar rate")),
        lambda t: "warn" if any(v < 0 for v in t["margin"].values()) else "neutral")
    if "system.health" in allowed:
        from apps.monitoring.models import Incident

        open_inc = Incident.objects.exclude(status="resolved")
        crit = open_inc.filter(severity__in=("high", "critical")).count()
        cards.append({"title": _("Open incidents"), "value": open_inc.count(),
                      "sub": _("%(n)s high or critical") % {"n": crit}, "icon": "emergency_home",
                      "link": _link("admin:monitoring_incident_changelist"),
                      "tone": "bad" if crit else ("warn" if open_inc.exists() else "good")})
    return cards


def _six_numbers(allowed: set[str]) -> list[dict]:
    """The six numbers (apps/analytics/six_numbers.py) for staff who may read reports. A failure leaves them out."""
    if "reports.view" not in allowed:
        return []
    import logging

    from django.utils.translation import get_language

    from apps.analytics import six_numbers

    try:
        data = six_numbers.build()
    except Exception:  # the home page must open even when one table is slow or missing
        logging.getLogger(__name__).exception("six numbers failed")
        return []
    ar = (get_language() or "").startswith("ar")
    out = []
    for m in six_numbers.METRICS:
        row = data["numbers"][m.key]
        text = six_numbers.shown(m, row)
        out.append({"key": m.key, "title": m.label_ar if ar else m.label_en,
                    "definition": m.definition_ar if ar else m.definition_en,
                    "value": text or _("Not enough yet"), "enough": text is not None, "sample": row["sample"],
                    "previous": six_numbers.shown(m, {"value": row["previous"]})})
    return out


def _area_cards(groups: list[dict]) -> list[dict]:
    """One card per area in AREAS order, built from sidebar_navigation(); an area with no visible item is left out."""
    from apps.core.admin_upgrade import AREAS, _bilingual

    by_title = {g["title"]: g for g in groups if g.get("separator")}
    out = []
    for key, en, ar, icon in AREAS:
        group = by_title.get(_bilingual(en, ar))
        if group and group["items"]:
            out.append({"key": key, "title": group["title"], "icon": icon, "items": group["items"],
                        "count": len(group["items"])})
    return out


def _quick_links(request, groups: list[dict]) -> list[dict]:
    """Shortcuts shown only when the page is in the user's sidebar (so the role check is the same one)."""
    from apps.core.admin_upgrade import _role_ok

    visible = {i["link"] for g in groups for i in g["items"]}
    allowed_tiles = {}
    try:
        from apps.core import rbac
        from apps.core.admin_api_home import build_tiles

        allowed_tiles = build_tiles(rbac.user_permissions(request.user))
    except Exception:  # a failing tile must not take the home page down
        allowed_tiles = {}

    def count(key, field):
        tile = allowed_tiles.get(key)
        return None if not tile or tile.get("error") else tile.get(field)

    spec = (
        ("admin:ops_approvals", _("Approvals waiting"), "approval", count("approvals", "pending")),
        ("admin:ops_notifications", _("Open alerts"), "notifications_active", count("alerts", "open")),
        ("admin:golive_checks", _("Go-live checks"), "rocket_launch", None),
        ("admin:security_centre", _("Security centre"), "shield", None),
        ("admin:ai_config", _("AI model and API key"), "key", None),
        ("admin:payments_finance", _("Finance overview"), "monitoring", None),
        ("admin:scraper_operations", _("Scraper operations"), "conveyor_belt", None),
    )
    links = []
    for name, title, icon, n in spec:
        link = _link(name)
        if link and link in visible:
            links.append({"title": title, "icon": icon, "link": link, "count": n})
    return links


def dashboard_callback(request, context):
    """Adds `cards` (KPIs), `area_cards` (the eight areas) and `quick_links` to the admin home context."""
    from apps.core import rbac
    from apps.core.admin_upgrade import sidebar_navigation

    from apps.core.owner_blockers import blocked_items

    allowed = rbac.user_permissions(request.user)
    groups = sidebar_navigation(request)
    context.update({
        "blocked": blocked_items(allowed),
        "cards": _cards(request, allowed),
        "six_numbers": _six_numbers(allowed),
        "area_cards": _area_cards(groups),
        "quick_links": _quick_links(request, groups),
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

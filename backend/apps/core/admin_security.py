"""Security centre, runbooks, go-live checks and the optional admin IP allowlist.

* Security centre (spec 09 req 2.3, 2.4): status of the detection rules in apps/monitoring/security_summary.py over
  the last 24 hours, the latest scheduled summaries, runbook links, and the access limits in force (two-step, step-up,
  idle and absolute session timeouts, IP allowlist).
* Go-live checks (spec 10 req 4.1): production settings, reusing apps/core/startup_checks.py, apps/core/go_live.py and
  the monitoring health checks. No secret value is ever read into a page: only names and OK / missing.
* AdminIPAllowlistMiddleware (master spec 20.3, M-20): when ADMIN_IP_ALLOWLIST is set, /admin/ answers 403 to any other
  address. Optional extra layer, never the only control.
"""
from __future__ import annotations

import ipaddress
import logging
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.cache import cache
from django.http import Http404, HttpResponseForbidden
from django.shortcuts import render
from django.urls import NoReverseMatch, reverse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

logger = logging.getLogger(__name__)

RUNBOOK_DIR = Path(__file__).resolve().parents[3] / "docs" / "runbooks"
SUMMARY_HOURS = 24

# rule key -> (spec group, what it watches, threshold setting or None)
RULE_INFO = {
    "failed_login_ip": (_("Brute-force sign-ins"), _("Many failed admin sign-ins from one address."),
                        "MONITORING_SECURITY_FAILED_LOGIN_PER_IP"),
    "mfa_lock": (_("Brute-force sign-ins"), _("A staff two-step device was locked after wrong codes."), None),
    "denied_requests": (_("Privilege escalation"), _("One person or address was refused many times."),
                        "MONITORING_SECURITY_DENIED_PER_ACTOR"),
    "admin_role_change": (_("Privilege escalation"), _("Roles granted or removed, two-step reset."), None),
    "mass_export": (_("Unusual exports"), _("One person asked for many data exports."),
                    "MONITORING_SECURITY_EXPORTS_PER_ACTOR"),
    "coupon_guessing": (_("Coupon abuse"), _("Many failed coupon codes from one person or address."),
                        "MONITORING_SECURITY_COUPON_FAILS"),
    "scraping_egress": (_("Scraping egress"), _("A source fetched far more pages than its own recent norm."),
                        "MONITORING_SECURITY_EGRESS_MIN_FETCHED"),
    "kill_switch": (_("Configuration changes"), _("A global switch or override was changed."), None),
    "flag_config_change": (_("Configuration changes"), _("Platform config or flags edited outside the flag screens."),
                           None),
}


def _badge(text, tone: str) -> str:
    colours = {"ok": ("#0A3836", "#d9f2e8"), "warn": ("#7a4b00", "#fdecc8"), "bad": ("#7f1d1d", "#fde2e2"),
               "off": ("#374151", "#e5e7eb")}
    fg, bg = colours.get(tone, colours["off"])
    return format_html('<span style="display:inline-block;padding:.1rem .6rem;border-radius:999px;'
                       'background:{};color:{};font-weight:600">{}</span>', bg, fg, text)


def _url(name: str, *args) -> str | None:
    try:
        return reverse(name, args=args)
    except NoReverseMatch:
        return None


# ── Runbooks ─────────────────────────────────────────────────────────────────
def runbooks() -> list[dict]:
    """The runbooks under docs/runbooks (title from the first heading). Empty when the folder is not on this server."""
    out = []
    if not RUNBOOK_DIR.is_dir():
        return out
    for path in sorted(RUNBOOK_DIR.glob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        title = path.stem.replace("-", " ").capitalize()
        try:
            first = path.read_text(encoding="utf-8").splitlines()[0]
            if first.startswith("#"):
                title = first.lstrip("# ").strip() or title
        except (OSError, IndexError, UnicodeDecodeError):
            pass
        out.append({"slug": path.stem, "title": title, "url": _url("admin:security_runbook", path.stem)})
    return out


def runbook_view(request, slug: str):
    match = next((rb for rb in runbooks() if rb["slug"] == slug), None)
    if match is None:
        raise Http404
    from django.contrib import admin

    text = (RUNBOOK_DIR / f"{slug}.md").read_text(encoding="utf-8")
    return render(request, "admin/core/security_runbook.html", {
        **admin.site.each_context(request), "title": match["title"], "text": text,
        "back_url": _url("admin:security_centre")})


# ── Security centre ──────────────────────────────────────────────────────────
def _fired_last_day() -> tuple[dict, bool]:
    """rule -> (count, severity) over the last 24 h, and whether detection could run."""
    from apps.monitoring import security_summary

    now = timezone.now()
    try:
        findings = security_summary.detect(now - timedelta(hours=SUMMARY_HOURS), now)
    except Exception:
        logger.exception("security centre: detection failed")
        return {}, False
    return {f.rule: (f.count, f.severity) for f in findings}, True


def _rule_rows() -> tuple[list, bool]:
    fired, ran = _fired_last_day()
    rows = []
    for key, (group, text, setting) in RULE_INFO.items():
        threshold = "-"
        if setting:
            from apps.monitoring import security_summary

            threshold = str(getattr(settings, setting, security_summary.DEFAULTS.get(setting, "-")))
        if not ran:
            status = _badge(_("Unknown"), "off")
        elif key in fired:
            count, severity = fired[key]
            status = _badge(_("Fired: %(n)s") % {"n": count}, "bad" if severity in ("high", "critical") else "warn")
        else:
            status = _badge(_("Quiet"), "ok")
        rows.append([group, text, threshold, status])
    return rows, ran


def _latest_runs(limit: int = 5) -> list[dict]:
    from apps.monitoring.models import SecuritySummaryRun

    return [{"at": r.created_at, "severity": r.severity, "findings": r.findings}
            for r in SecuritySummaryRun.objects.order_by("-created_at")[:limit]]


def allowlist() -> list:
    """Parsed ADMIN_IP_ALLOWLIST (a comma separated string or a list of addresses and networks). Bad entries are logged."""
    raw = getattr(settings, "ADMIN_IP_ALLOWLIST", "") or ""
    items = [x.strip() for x in (raw.split(",") if isinstance(raw, str) else raw) if str(x).strip()]
    nets = []
    for item in items:
        try:
            nets.append(ipaddress.ip_network(item, strict=False))
        except ValueError:
            logger.warning("ADMIN_IP_ALLOWLIST: ignored an invalid entry")
    return nets


def access_rows(request) -> list:
    from apps.accounts import admin_session, mfa
    from apps.core.audit import client_ip

    nets = allowlist()

    def minutes(seconds: int):
        return _("Off") if not seconds else _("%(n)s minutes") % {"n": seconds // 60}

    return [
        [_("Two-step sign-in for staff"), _badge(_("On"), "ok") if mfa.mfa_required_setting() else _badge(_("Off"), "bad")],
        [_("Step-up window for sensitive actions"), _("%(n)s minutes") % {"n": int(getattr(settings, "ADMIN_STEPUP_MINUTES", 10))}],
        [_("Idle sign-out"), minutes(admin_session.idle_seconds())],
        [_("Absolute sign-out"), minutes(admin_session.absolute_seconds())],
        [_("Admin IP allowlist"),
         _badge(_("%(n)s entries") % {"n": len(nets)}, "ok") if nets else _badge(_("Off (optional)"), "off")],
        [_("Your address"), client_ip(request) or "-"],
    ]


def break_glass_rows(limit: int = 20) -> list:
    """M20.3b: the latest break-glass codes (never the code itself): who, why, when, state."""
    from apps.accounts import break_glass
    from apps.accounts.models_mfa import BreakGlassCode

    labels = {"active": _badge(_("Active"), "bad"), "used": _badge(_("Used"), "warn"),
              "expired": _badge(_("Expired"), "off"), "revoked": _badge(_("Revoked"), "off")}
    now = timezone.now()
    return [[r.user.email, r.reason, f"{r.created_at:%Y-%m-%d %H:%M}", f"{r.expires_at:%Y-%m-%d %H:%M}",
             f"{r.used_at:%Y-%m-%d %H:%M}" if r.used_at else "-", labels[break_glass.state(r, now)]]
            for r in BreakGlassCode.objects.select_related("user").order_by("-created_at")[:limit]]


def security_centre(request):
    from django.contrib import admin

    rows, ran = _rule_rows()
    return render(request, "admin/core/security_centre.html", {
        **admin.site.each_context(request), "title": _("Security centre"),
        "rules_table": {"headers": [_("Group"), _("What it watches"), _("Threshold"), _("Last 24 hours")], "rows": rows},
        "detection_ran": ran, "hours": SUMMARY_HOURS, "runs": _latest_runs(),
        "access_table": {"headers": [_("Setting"), _("Value")], "rows": access_rows(request)},
        "break_glass_table": {"headers": [_("Account"), _("Reason"), _("Issued (UTC)"), _("Expires (UTC)"),
                                          _("Used (UTC)"), _("State")], "rows": break_glass_rows()},
        "runbooks": runbooks(), "audit_url": _url("admin:core_auditevent_changelist"),
        "notifications_url": _url("admin:core_adminnotification_changelist")})


# ── Go-live checks ───────────────────────────────────────────────────────────
OK, WARN, FAIL = "ok", "warn", "fail"


def _row(name, status, detail):
    return {"name": name, "status": status, "detail": detail}


def _from_health(name, result: dict):
    status = {"healthy": OK, "warning": WARN, "error": FAIL}.get(result.get("status"), WARN)
    return _row(name, status, result.get("message", ""))


def golive_checks() -> list[dict]:
    from apps.core import error_tracking, startup_checks

    rows = []
    rows.append(_row(_("DEBUG is off"), FAIL if settings.DEBUG else OK,
                     _("DEBUG is on. Turn it off.") if settings.DEBUG else _("DEBUG is off.")))
    hosts = [h for h in settings.ALLOWED_HOSTS]
    bad_hosts = (not hosts) or "*" in hosts or all(h in ("localhost", "127.0.0.1", "[::1]", "testserver") for h in hosts)
    rows.append(_row(_("Allowed hosts"), FAIL if bad_hosts else OK,
                     _("Set the real domain names in ALLOWED_HOSTS (no * and not only localhost).") if bad_hosts
                     else _("%(n)s host name(s) set.") % {"n": len(hosts)}))
    https = bool(getattr(settings, "SECURE_SSL_REDIRECT", False))
    rows.append(_row(_("HTTPS redirect"), OK if https else (WARN if settings.DEBUG else FAIL),
                     _("HTTP is redirected to HTTPS.") if https else _("SECURE_SSL_REDIRECT is off.")))
    hsts = int(getattr(settings, "SECURE_HSTS_SECONDS", 0) or 0)
    rows.append(_row(_("HSTS"), OK if hsts >= 31536000 else (WARN if hsts else FAIL),
                     _("HSTS lasts %(n)s seconds.") % {"n": hsts} if hsts else _("HSTS is off.")))
    cookies = bool(getattr(settings, "SESSION_COOKIE_SECURE", False) and getattr(settings, "CSRF_COOKIE_SECURE", False))
    rows.append(_row(_("Secure cookies"), OK if cookies else FAIL,
                     _("Session and CSRF cookies are HTTPS only.") if cookies
                     else _("SESSION_COOKIE_SECURE and CSRF_COOKIE_SECURE must both be on.")))
    env = startup_checks.env_status()
    for name, state in env.items():
        rows.append(_row(_("Setting %(name)s") % {"name": name}, OK if state == startup_checks.OK else (
            WARN if state == startup_checks.WEAK else FAIL),
            _("Set.") if state == startup_checks.OK else _("Weak value.") if state == startup_checks.WEAK else _("Missing.")))
    mocks = [m.split("=")[0] for m in startup_checks.mock_switches_on()]
    rows.append(_row(_("No mock providers"), FAIL if mocks else OK,
                     _("A mock switch is on: %(names)s") % {"names": ", ".join(mocks)} if mocks
                     else _("No mock switch is on.")))
    try:
        from apps.monitoring import health_extra

        rows.append(_from_health(_("Celery beat"), health_extra.check_beat()))
        backup = health_extra.check_backup()
        rows.append(_row(_("Backups"), {"healthy": OK, "warning": WARN}.get(backup["status"], FAIL), backup["message"]))
        rows.append(_from_health(_("Restore drill"), health_extra.check_restore_drill()))
    except Exception:
        logger.exception("go-live: health checks failed")
        rows.append(_row(_("Celery beat and backups"), FAIL, _("The health checks could not run.")))
    import os

    dsn = bool(os.getenv("SENTRY_DSN", "").strip())
    started = bool(error_tracking._state.get("initialised"))
    rows.append(_row(_("Error tracking"), OK if dsn and started else (WARN if dsn else FAIL),
                     _("Connected.") if dsn and started else _("SENTRY_DSN is set but the SDK is not started in this process.")
                     if dsn else _("SENTRY_DSN is not set.")))
    from apps.accounts import mfa

    rows.append(_row(_("Two-step sign-in required"), OK if mfa.mfa_required_setting() else FAIL,
                     _("Required for all staff.") if mfa.mfa_required_setting() else _("ADMIN_MFA_REQUIRED is off.")))
    return rows


def _completeness() -> dict | None:
    """Counts from apps/core/go_live.py (features not mapped, stubs). None when the repository files are not deployed."""
    from apps.core import go_live

    cached = cache.get("golive:completeness")
    if cached is not None:
        return cached or None
    try:
        if not go_live.repo_files_available():
            cache.set("golive:completeness", {}, 300)
            return None
        unmapped = go_live.unmapped_all()
        out = {"unmapped": sum(len(v) for v in unmapped.values()), "stubs": len(go_live.unblocked_backend_stubs())}
    except Exception:
        logger.exception("go-live completeness scan failed")
        return None
    cache.set("golive:completeness", out, 300)
    return out


def golive_page(request):
    from django.contrib import admin

    rows = golive_checks()
    tone = {OK: "ok", WARN: "warn", FAIL: "bad"}
    label = {OK: _("Pass"), WARN: _("Check"), FAIL: _("Fail")}
    table = {"headers": [_("Check"), _("Result"), _("Detail")],
             "rows": [[r["name"], _badge(label[r["status"]], tone[r["status"]]), r["detail"]] for r in rows]}
    return render(request, "admin/core/golive_checks.html", {
        **admin.site.each_context(request), "title": _("Go-live checks"), "table": table,
        "failed": sum(r["status"] == FAIL for r in rows), "warned": sum(r["status"] == WARN for r in rows),
        "completeness": _completeness()})


# ── Admin IP allowlist ───────────────────────────────────────────────────────
class AdminIPAllowlistMiddleware:
    """403 for /admin/ requests from an address outside ADMIN_IP_ALLOWLIST. No setting, no effect.

    Uses REMOTE_ADDR as the audit log does. Behind a proxy, make sure REMOTE_ADDR is the client (not the proxy), or
    list the proxy.  Place it right after apps.core.audit.AuditMiddleware so refusals are logged.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        prefix = "/" + str(getattr(settings, "ADMIN_URL", "admin/")).lstrip("/")
        if request.path.startswith(prefix):
            nets = allowlist()
            if nets:
                from apps.core.audit import client_ip

                try:
                    addr = ipaddress.ip_address(client_ip(request))
                except ValueError:
                    addr = None
                if addr is None or not any(addr in n for n in nets):
                    return HttpResponseForbidden("Forbidden")
        return self.get_response(request)


def register():
    from apps.core import admin_upgrade
    from apps.core.admin_gates import gated, table_probe

    # Gate (spec 01 req 1.2). Old registry: security_console is OFF by default; go-live had no flag, probe only.
    probe = table_probe("core.AuditEvent")
    sec_view, sec_page = gated(admin_upgrade.register_admin_view, admin_upgrade.register_page,
                               flag="security_console", flag_default=False, probe=probe)
    sec_view("security-centre/", security_centre, name="security_centre", permission="audit.view")
    sec_view("security-centre/runbook/<slug:slug>/", runbook_view, name="security_runbook", permission="audit.view")
    admin_upgrade.register_admin_view("go-live/", golive_page, name="golive_checks", permission="system.health",
                                      probe=probe)
    sec_page("monitoring", title_en="Security centre", title_ar="مركز الأمان", icon="shield",
             url_name="admin:security_centre", permission="audit.view")
    admin_upgrade.register_page("settings", title_en="Go-live checks", title_ar="فحوصات الإطلاق", icon="rocket_launch",
                                url_name="admin:golive_checks", permission="system.health", probe=probe)

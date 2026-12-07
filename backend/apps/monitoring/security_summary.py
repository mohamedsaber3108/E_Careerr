"""Security detection rules and one scheduled summary (spec 09 task 5, req 2.3).

Rules read the insert-only AuditEvent table over a time window. They never
alert per event. One run produces at most ONE admin notification (category
"security") that lists every rule that fired, so the on-call person reads a
single digest. Nothing is sent when no rule fires.

Rules (thresholds are settings, defaults below):
  failed_login_ip     failed Django-admin sign-ins from one IP
  denied_requests     denied (401/403) admin requests by one actor or IP
  mfa_lock            staff two-step device locked (any lock)
  mass_export         one actor requests many exports
  admin_role_change   role grants, revokes, custom role edits, MFA resets
  kill_switch         global switch or per-scope override changed
  scraping_egress     one source fetched far more pages than its own recent norm
  coupon_guessing     many failed coupon attempts by one user or one IP
  flag_config_change  platform config or flag rows edited outside the flag screens

Config and flag changes and role grants are read from the admin audit rows
(admin_role_change, kill_switch). Scraping egress counts ScraperRun.fetched per
source, so no scraper code changes. Failed coupon attempts are audit rows with
action "coupon.attempt_failed", written by `record_failed_coupon()` below.

Not covered (needs an audit hook in accounts LoginView, owned by the auth
work): failed sign-ins on the public `/auth/login/` endpoint. They leave no
audit row today. See docs/runbooks/security-alerts.md, "Known gaps".
"""
from __future__ import annotations

import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from django.conf import settings
from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.core.models import AuditEvent

logger = logging.getLogger(__name__)

SEVERITY_ORDER = ("info", "warning", "high", "critical")
MAX_LINES_PER_RULE = 5

DEFAULTS = {
    "MONITORING_SECURITY_FAILED_LOGIN_PER_IP": 5,
    "MONITORING_SECURITY_DENIED_PER_ACTOR": 20,
    "MONITORING_SECURITY_EXPORTS_PER_ACTOR": 5,
    "MONITORING_SECURITY_COUPON_FAILS": 10,
    "MONITORING_SECURITY_EGRESS_MIN_FETCHED": 2000,
    "MONITORING_SECURITY_EGRESS_FACTOR": 5,
}


def _threshold(name: str) -> int:
    return int(getattr(settings, name, DEFAULTS[name]))


@dataclass
class Finding:
    rule: str
    severity: str
    count: int
    lines: list = field(default_factory=list)


def _top(counter: Counter, label: str) -> list:
    rows = counter.most_common(MAX_LINES_PER_RULE)
    lines = [f"{key or 'unknown'}: {n} {label}" for key, n in rows]
    if len(counter) > MAX_LINES_PER_RULE:
        lines.append(f"... and {len(counter) - MAX_LINES_PER_RULE} more")
    return lines


def _window(since: datetime, until: datetime):
    return AuditEvent.objects.filter(created_at__gte=since, created_at__lt=until)


def rule_failed_login_ip(qs) -> Finding | None:
    limit = _threshold("MONITORING_SECURITY_FAILED_LOGIN_PER_IP")
    rows = (qs.filter(action__startswith="failed login").values("ip")
            .annotate(n=Count("id")).filter(n__gte=limit))
    hot = Counter({r["ip"]: r["n"] for r in rows})
    if not hot:
        return None
    return Finding("failed_login_ip", "high", sum(hot.values()), _top(hot, "failed sign-ins"))


def rule_denied_requests(qs) -> Finding | None:
    limit = _threshold("MONITORING_SECURITY_DENIED_PER_ACTOR")
    rows = (qs.filter(result="denied", action__startswith="denied ")
            .values("actor_email", "ip").annotate(n=Count("id")).filter(n__gte=limit))
    hot = Counter({f"{r['actor_email'] or 'anonymous'} from {r['ip'] or '?'}": r["n"] for r in rows})
    if not hot:
        return None
    return Finding("denied_requests", "warning", sum(hot.values()), _top(hot, "denied requests"))


def rule_mfa_lock(qs) -> Finding | None:
    rows = qs.filter(action="mfa.locked").values("actor_email").annotate(n=Count("id"))
    hot = Counter({r["actor_email"]: r["n"] for r in rows})
    if not hot:
        return None
    return Finding("mfa_lock", "high", sum(hot.values()), _top(hot, "lock(s)"))


def rule_mass_export(qs) -> Finding | None:
    limit = _threshold("MONITORING_SECURITY_EXPORTS_PER_ACTOR")
    rows = (qs.filter(action="exports.request").values("actor_email")
            .annotate(n=Count("id")).filter(n__gte=limit))
    hot = Counter({r["actor_email"]: r["n"] for r in rows})
    # unusual volume (rows or exports in 24 h) raised by apps/core/exports.py check_unusual_volume
    for r in qs.filter(action="exports.volume_alert").values("actor_email").annotate(n=Count("id")):
        hot[r["actor_email"]] += r["n"]
    if not hot:
        return None
    return Finding("mass_export", "high", sum(hot.values()), _top(hot, "export requests"))


def rule_admin_role_change(qs) -> Finding | None:
    match = Q(action__in=("roles.grant", "roles.revoke", "mfa.reset")) | Q(action__startswith="roles.custom.")
    rows = qs.filter(match, result="allowed").values("action", "actor_email").annotate(n=Count("id"))
    hot = Counter({f"{r['action']} by {r['actor_email'] or 'cli'}": r["n"] for r in rows})
    if not hot:
        return None
    return Finding("admin_role_change", "high", sum(hot.values()), _top(hot, "change(s)"))


def rule_kill_switch(qs) -> Finding | None:
    rows = (qs.filter(result="allowed",
                      action__in=("flags.global.set", "flags.override.set", "flags.override.remove"))
            .values("action", "target", "actor_email").annotate(n=Count("id")))
    hot = Counter({f"{r['action']} {r['target']} by {r['actor_email']}": r["n"] for r in rows})
    if not hot:
        return None
    severity = "high" if any(k.startswith("flags.global.set") for k in hot) else "warning"
    return Finding("kill_switch", severity, sum(hot.values()), _top(hot, "change(s)"))


COUPON_ACTION = "coupon.attempt_failed"


def record_failed_coupon(*, request=None, user=None, code_hint: str = "") -> None:
    """Call when a checkout coupon code is refused (unknown or not usable). Stores one audit row with
    the user and IP and only the first 2 characters of the code, never the whole guess."""
    from apps.core.audit import record

    record(request=request, actor=user, action=COUPON_ACTION, result="denied",
           target=("coupon:" + (code_hint or "")[:2]))


def rule_coupon_guessing(qs) -> Finding | None:
    limit = _threshold("MONITORING_SECURITY_COUPON_FAILS")
    rows = qs.filter(action=COUPON_ACTION).values("actor_email", "ip").annotate(n=Count("id")).filter(n__gte=limit)
    hot = Counter({f"{r['actor_email'] or 'anonymous'} from {r['ip'] or '?'}": r["n"] for r in rows})
    if not hot:
        return None
    return Finding("coupon_guessing", "warning", sum(hot.values()), _top(hot, "failed coupon attempts"))


def rule_flag_config_change(qs) -> Finding | None:
    """Writes to the platform config or flag rows. Audit middleware names these "<METHOD> <path>"."""
    match = Q(action__contains="/admin-api/platform-config/") | Q(action__contains="/admin-api/feature-flags/")
    rows = qs.filter(match, result="allowed").values("action", "actor_email").annotate(n=Count("id"))
    hot = Counter({f"{r['action']} by {r['actor_email']}": r["n"] for r in rows})
    if not hot:
        return None
    return Finding("flag_config_change", "warning", sum(hot.values()), _top(hot, "change(s)"))


def _egress(since: datetime, until: datetime) -> Finding | None:
    """Sources whose fetched-page total in the window is at least MIN and FACTOR times their usual
    amount for a window of the same length (average of the previous 7 days)."""
    from apps.scraper.models import ScraperRun

    min_fetched = _threshold("MONITORING_SECURITY_EGRESS_MIN_FETCHED")
    factor = _threshold("MONITORING_SECURITY_EGRESS_FACTOR")
    span = until - since
    now_rows = (ScraperRun.objects.filter(started_at__gte=since, started_at__lt=until)
                .values("source_id", "source__name").annotate(total=Sum("fetched")))
    hot = Counter()
    for r in now_rows:
        total = r["total"] or 0
        if total < min_fetched:
            continue
        base_from = since - timedelta(days=7)
        prior = (ScraperRun.objects.filter(source_id=r["source_id"], started_at__gte=base_from, started_at__lt=since)
                 .aggregate(t=Sum("fetched"))["t"] or 0)
        usual = prior * (span / timedelta(days=7))
        if total >= factor * max(usual, 1):
            hot[f"{r['source__name'] or r['source_id']}: {total} pages (usual about {int(usual)})"] = total
    if not hot:
        return None
    return Finding("scraping_egress", "high", sum(hot.values()), [f"{k}" for k, _ in hot.most_common(MAX_LINES_PER_RULE)])


RULES = (rule_failed_login_ip, rule_denied_requests, rule_mfa_lock, rule_mass_export,
         rule_admin_role_change, rule_kill_switch, rule_coupon_guessing, rule_flag_config_change)


def detect(since: datetime, until: datetime) -> list:
    qs = _window(since, until)
    findings = []
    for rule in RULES:
        try:
            found = rule(qs)
        except Exception:  # one broken rule must not hide the others
            logger.exception("security rule %s failed", rule.__name__)
            continue
        if found:
            findings.append(found)
    try:
        egress = _egress(since, until)
        if egress:
            findings.append(egress)
    except Exception:
        logger.exception("security rule scraping_egress failed")
    return findings


def top_severity(findings: list) -> str:
    return max((f.severity for f in findings), key=SEVERITY_ORDER.index, default="info")


def render(findings: list) -> str:
    out = []
    for f in findings:
        out.append(f"[{f.severity}] {f.rule} ({f.count})")
        out.extend(f"  - {line}" for line in f.lines)
    return "\n".join(out)


def run_summary(now: datetime | None = None, hours: int | None = None) -> dict:
    """Detect over the last `hours` and raise one notification when something fired."""
    from apps.core.admin_notifications import raise_notification

    now = now or timezone.now()
    hours = hours or int(getattr(settings, "MONITORING_SECURITY_SUMMARY_HOURS", 6))
    findings = detect(now - timedelta(hours=hours), now)
    if not findings:
        return {"findings": 0}
    total = sum(f.count for f in findings)
    note = raise_notification(
        category="security",
        severity=top_severity(findings),
        title=f"Security summary: {len(findings)} rule(s) fired, {total} event(s), last {hours} h",
        body=render(findings),
        dedupe_key=f"security-summary:{now:%Y%m%d%H}",
        entity_ref="security-summary",
    )
    _record_run(now, hours, findings, note)
    return {"findings": len(findings), "events": total, "rules": [f.rule for f in findings]}


def _record_run(now, hours, findings, note=None):
    """Keep the structured result so the console can list it and open the audit rows. Never raises."""
    from .models import SecuritySummaryRun

    try:
        nid = getattr(note, "pk", None)
        if nid is not None and SecuritySummaryRun.objects.filter(notification_id=nid).exists():
            nid = None  # same-hour repeat: the notification row is shared, keep one run per row id
        SecuritySummaryRun.objects.create(
            created_at=now, window_start=now - timedelta(hours=hours), window_end=now,
            severity=top_severity(findings), notification_id=nid,
            findings=[{"rule": f.rule, "severity": f.severity, "count": f.count, "lines": f.lines} for f in findings])
    except Exception:
        logger.exception("security summary run not recorded")


_LINE = re.compile(r"^\[(info|warning|high|critical)\] (\w+) \((\d+)\)$")


def backfill_from_notifications(limit: int = 30) -> int:
    """Create runs for summaries sent before runs were stored, by reading the notification text."""
    from apps.core.models import AdminNotification

    from .models import SecuritySummaryRun

    hours = int(getattr(settings, "MONITORING_SECURITY_SUMMARY_HOURS", 6))
    done = set(SecuritySummaryRun.objects.exclude(notification_id=None).values_list("notification_id", flat=True))
    n = 0
    for note in AdminNotification.objects.filter(entity_ref="security-summary").order_by("-first_seen")[:limit]:
        if note.pk in done:
            continue
        findings = []
        for raw in (note.body or "").splitlines():
            m = _LINE.match(raw)
            if m:
                findings.append({"rule": m.group(2), "severity": m.group(1), "count": int(m.group(3)), "lines": []})
            elif raw.startswith("  - ") and findings:
                findings[-1]["lines"].append(raw[4:])
        if not findings:
            continue
        SecuritySummaryRun.objects.create(
            created_at=note.first_seen, window_start=note.first_seen - timedelta(hours=hours),
            window_end=note.first_seen, severity=note.severity, notification_id=note.pk, findings=findings)
        n += 1
    return n


def _rule_filters():
    return {
        "failed_login_ip": Q(action__startswith="failed login"),
        "denied_requests": Q(result="denied", action__startswith="denied "),
        "mfa_lock": Q(action="mfa.locked"),
        "mass_export": Q(action__in=("exports.request", "exports.volume_alert")),
        "admin_role_change": (Q(action__in=("roles.grant", "roles.revoke", "mfa.reset"))
                              | Q(action__startswith="roles.custom.")) & Q(result="allowed"),
        "kill_switch": Q(result="allowed", action__in=("flags.global.set", "flags.override.set",
                                                       "flags.override.remove")),
        "coupon_guessing": Q(action=COUPON_ACTION),
        "flag_config_change": (Q(action__contains="/admin-api/platform-config/")
                               | Q(action__contains="/admin-api/feature-flags/")) & Q(result="allowed"),
    }


def drill_down(rule: str, since: datetime, until: datetime, limit: int = 100) -> dict | None:
    """The rows behind one rule in a summary window: audit rows, or scraper runs for scraping_egress.
    None for an unknown rule. Rows are not threshold-filtered: they are everything the rule looks at."""
    if rule == "scraping_egress":
        from apps.scraper.models import ScraperRun

        runs = (ScraperRun.objects.filter(started_at__gte=since, started_at__lt=until)
                .select_related("source").order_by("-fetched")[:limit])
        return {"kind": "scraper_runs", "rows": [
            {"id": str(r.pk), "source": r.source.name, "started_at": r.started_at.isoformat(), "fetched": r.fetched}
            for r in runs]}
    flt = _rule_filters().get(rule)
    if flt is None:
        return None
    rows = _window(since, until).filter(flt).order_by("-created_at")[:limit]
    return {"kind": "audit", "rows": [
        {"id": r.pk, "created_at": r.created_at.isoformat(), "actor_email": r.actor_email, "action": r.action,
         "target": r.target, "result": r.result, "ip": r.ip, "status_code": r.status_code} for r in rows]}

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
    raise_notification(
        category="security",
        severity=top_severity(findings),
        title=f"Security summary: {len(findings)} rule(s) fired, {total} event(s), last {hours} h",
        body=render(findings),
        dedupe_key=f"security-summary:{now:%Y%m%d%H}",
        entity_ref="security-summary",
    )
    return {"findings": len(findings), "events": total, "rules": [f.rule for f in findings]}

"""Admin "system health" panel data (spec 09 task 2, the part that needs no owner input).

One read-only endpoint that joins what already exists: the live component checks of
`SystemHealthView`, the stored synthetic check results (apps.monitoring), the open
health and security alerts, and whether error tracking is configured. It runs no new
probes against third parties and never returns a secret (only "configured yes/no").

The error-tracking HOST (GlitchTip) is an owner decision. Until it is chosen the panel
shows the Sentry-compatible DSN as configured or not, nothing else.
"""
from __future__ import annotations

import os

from django.conf import settings
from django.db.models import Count
from rest_framework.views import APIView

from apps.core import rbac
from apps.core.models import AdminNotification
from apps.core.role_views import _ok

SYNTHETIC_ROWS = 20
RANK = {"healthy": 0, "not_configured": 0, "warning": 1, "error": 2}


def _live_checks(request) -> list:
    from apps.core.admin_api_views import SystemHealthView

    try:
        return list(SystemHealthView().get(request).data.get("checks", []))
    except Exception as exc:  # the panel must still load when one probe breaks
        return [{"name": "Health probes", "status": "error", "message": str(exc)[:200]}]


def _synthetic() -> dict:
    from apps.monitoring.models import SyntheticCheckResult

    names = list(SyntheticCheckResult.objects.order_by().values_list("name", flat=True).distinct()[:SYNTHETIC_ROWS])
    latest = []
    for name in names:
        row = SyntheticCheckResult.objects.filter(name=name).order_by("-checked_at", "-id").first()
        latest.append({
            "name": row.name, "passed": row.passed, "status_code": row.status_code,
            "latency_ms": row.latency_ms, "checked_at": row.checked_at.isoformat(),
            "detail": row.detail if row.name == "direct_link_sample" else None,
        })
    return {
        "enabled": bool(getattr(settings, "MONITORING_SYNTHETIC_ENABLED", False)),
        "checks": latest,
    }


def _alerts() -> dict:
    qs = AdminNotification.objects.exclude(status="resolved").filter(category__in=("health", "security"))
    return {
        "open_by_severity": {r["severity"]: r["n"] for r in qs.values("severity").annotate(n=Count("id"))},
        "open_total": qs.count(),
    }


class SystemHealthSummaryView(APIView):
    permission_classes = [rbac.HasAdminPermission("system.health")]

    def get(self, request):
        from apps.monitoring import csp_reports, health_extra, heartbeat

        checks = _live_checks(request) + health_extra.all_checks()
        synthetic = _synthetic()
        alerts = _alerts()
        worst = max((RANK.get(c.get("status"), 1) for c in checks), default=0)
        if any(not c["passed"] for c in synthetic["checks"]):
            worst = max(worst, 1)
        overall = {0: "healthy", 1: "warning", 2: "error"}[worst]
        return _ok({
            "overall": overall,
            "checks": checks,
            "synthetic": synthetic,
            "alerts": alerts,
            "beat": heartbeat.beat_status(),
            "csp_reports": csp_reports.summary(),
            "error_tracking": {"dsn_configured": bool(os.getenv("SENTRY_DSN", "").strip())},
            "security_summary_enabled": bool(getattr(settings, "MONITORING_SECURITY_SUMMARY_ENABLED", False)),
        })

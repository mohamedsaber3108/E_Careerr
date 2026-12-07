"""Security console API (mounted in apps/core/admin_urls.py).

Security summary history (audit.view + switch `security_console`, OFF by default):
  GET /admin-api/security/summaries/                       last 30 runs with each rule's count
  GET /admin-api/security/summaries/<id>/rows/?rule=NAME   the audit rows (or scraper runs) behind one rule
Scans and restore drills (system.health + switch `issue_center`):
  GET        /admin-api/scans/?report=<id>                 latest reports and the findings of one
  GET, POST  /admin-api/drills/                            restore drill log
"""
from __future__ import annotations

from datetime import date

from rest_framework import status
from rest_framework.views import APIView

from apps.core import rbac
from apps.core.audit import record
from apps.core.flags import FeatureEnabled
from apps.core.role_views import _body, _fail, _ok

from . import security_summary
from .models import RestoreDrill, ScanFinding, ScanReport, SecuritySummaryRun

HISTORY = 30


class SecuritySummaryListView(APIView):
    permission_classes = [rbac.HasAdminPermission("audit.view"), FeatureEnabled("security_console", default=False)]

    def get(self, request):
        # Read only: old notifications are turned into runs by `manage.py backfill_security_summaries`.
        runs = SecuritySummaryRun.objects.all()[:HISTORY]
        return _ok({"summaries": [{
            "id": r.pk, "created_at": r.created_at.isoformat(), "severity": r.severity,
            "window_start": r.window_start.isoformat(), "window_end": r.window_end.isoformat(),
            "rules": [{"rule": f["rule"], "severity": f["severity"], "count": f["count"], "lines": f.get("lines", [])}
                      for f in r.findings],
        } for r in runs]})


class SecuritySummaryRowsView(APIView):
    permission_classes = [rbac.HasAdminPermission("audit.view"), FeatureEnabled("security_console", default=False)]

    def get(self, request, run_id):
        run = SecuritySummaryRun.objects.filter(pk=run_id).first()
        if run is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        rule = request.query_params.get("rule", "")
        if rule not in {f["rule"] for f in run.findings}:
            return _fail("That rule did not fire in this summary.", "bad_rule", status.HTTP_400_BAD_REQUEST, "rule")
        data = security_summary.drill_down(rule, run.window_start, run.window_end)
        return _ok(data)


def _issue_perms():
    return [rbac.HasAdminPermission("system.health"), FeatureEnabled("issue_center", default=False)]


class ScanListView(APIView):
    permission_classes = _issue_perms()

    def get(self, request):
        reports = list(ScanReport.objects.all()[:30])
        rid = request.query_params.get("report")
        chosen = next((r for r in reports if str(r.pk) == rid), reports[0] if reports else None)
        return _ok({
            "reports": [{"id": r.pk, "kind": r.kind, "label": r.label, "imported_at": r.imported_at.isoformat(),
                         "total": r.total, "critical": r.critical, "high": r.high, "moderate": r.moderate,
                         "low": r.low} for r in reports],
            "findings": [{"severity": f.severity, "identifier": f.identifier, "location": f.location,
                          "detail": f.detail} for f in (chosen.findings.all()[:200] if chosen else [])],
            "report_id": chosen.pk if chosen else None,
        })


def _drill(d: RestoreDrill) -> dict:
    return {"id": d.pk, "performed_on": d.performed_on.isoformat(), "duration_minutes": d.duration_minutes,
            "result": d.result, "notes": d.notes, "recorded_by": d.recorded_by.email if d.recorded_by_id else "",
            "created_at": d.created_at.isoformat()}


class DrillListCreateView(APIView):
    permission_classes = _issue_perms()

    def get(self, request):
        return _ok({"drills": [_drill(d) for d in RestoreDrill.objects.select_related("recorded_by")[:50]]})

    def post(self, request):
        body = _body(request)
        try:
            when = date.fromisoformat(str(body.get("performed_on")))
        except ValueError:
            return _fail("Enter the drill date.", "bad_date", status.HTTP_400_BAD_REQUEST, "performed_on")
        if when > date.today():
            return _fail("The date cannot be in the future.", "future_date", status.HTTP_400_BAD_REQUEST, "performed_on")
        mins = body.get("duration_minutes")
        if isinstance(mins, bool) or not isinstance(mins, int) or not 0 < mins <= 7 * 24 * 60:
            return _fail("Enter the duration in minutes.", "bad_duration", status.HTTP_400_BAD_REQUEST, "duration_minutes")
        if body.get("result") not in {c for c, _ in RestoreDrill.RESULT_CHOICES}:
            return _fail("Pick a result.", "bad_result", status.HTTP_400_BAD_REQUEST, "result")
        d = RestoreDrill.objects.create(performed_on=when, duration_minutes=mins, result=body["result"],
                                        notes=str(body.get("notes") or "")[:2000], recorded_by=request.user)
        record(request=request, action="drill.record", target=f"drill:{d.pk}", after={"result": d.result})
        return _ok(_drill(d), status.HTTP_201_CREATED)

"""P01: CSV export of the audit log, GET /admin-api/audit/export/.

The same filters as the viewer (actor, action, target, result, from, to), newest first, at most 5000 rows.
Needs `audit.view` and a recent step-up code. The export is itself audited (who, which filters, how many rows) in the
same transaction: if that row cannot be written, no file is sent.
"""
from __future__ import annotations

import csv

from django.db import transaction
from django.http import HttpResponse

from apps.accounts.mfa import RequiresStepUp
from apps.core.audit import AuditEventListView, AuditWriteFailed, record_strict
from apps.core.exports import safe_cell
from apps.core.rbac import HasAdminPermission
from apps.core.role_views import _audit_down

EXPORT_MAX_ROWS = 5000
# No before/after columns: they can hold record data, and the screen already shows them to staff with audit.view.
EXPORT_COLUMNS = ["id", "created_at", "actor_email", "action", "target", "method", "path", "status_code", "result",
                  "ip", "reason"]
FILTERS = ("actor", "action", "target", "result", "from", "to")


class AuditEventExportView(AuditEventListView):
    pagination_class = None

    def get_permissions(self):
        return [HasAdminPermission("audit.view")(), RequiresStepUp()]

    def list(self, request, *args, **kwargs):
        qs = self.get_queryset()  # bad dates answer 400 here, before anything is audited or sent
        rows = list(qs[:EXPORT_MAX_ROWS])
        total = qs.count()
        filters = {k: request.query_params[k][:100] for k in FILTERS if request.query_params.get(k)}
        try:
            with transaction.atomic():
                record_strict(request=request, action="audit.export", target="audit_log", result="allowed",
                              status_code=200, reason="CSV export",
                              after={"filters": filters, "rows": len(rows), "total_matching": total,
                                     "truncated": total > len(rows)})
        except AuditWriteFailed:
            return _audit_down()
        resp = HttpResponse(content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = 'attachment; filename="audit-log.csv"'
        resp["X-Export-Truncated"] = "true" if total > len(rows) else "false"
        w = csv.writer(resp)
        w.writerow(EXPORT_COLUMNS)
        for r in rows:
            w.writerow([safe_cell(v) for v in (
                r.pk, r.created_at.isoformat(), r.actor_email, r.action, r.target, r.method, r.path,
                r.status_code if r.status_code is not None else "", r.result, r.ip, r.reason)])
        return resp

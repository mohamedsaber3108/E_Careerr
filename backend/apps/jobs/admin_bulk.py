"""P01: bulk approve / reject of jobs for the admin console (POST /admin-api/jobs/bulk-moderate/).

Needs `jobs.moderate`, a recent step-up code (when MFA is on) and a reason. Writes one audit row per job
(target job:<id>) in the same transaction, so a change never stands without its audit row.
Kill switch: flag `bulk_job_moderation` (on when no row exists; switch it off to stop bulk changes).
"""
from __future__ import annotations

from django.db import transaction
from rest_framework import status
from rest_framework.views import APIView

from apps.accounts.mfa import RequiresStepUp
from apps.core import rbac
from apps.core.audit import record_strict
from apps.core.flags import FeatureEnabled
from apps.core.role_views import _audit_down, _AuditWriteFailed, _body, _fail, _ok
from apps.jobs.models import Job

MAX_JOBS = 100
ACTIONS = {
    "approve": {"status": "active", "quality_state": "active"},
    "reject": {"status": "archived", "quality_state": "rejected"},
}


class BulkModerateView(APIView):
    permission_classes = [FeatureEnabled("bulk_job_moderation", default=True),
                          rbac.HasAdminPermission("jobs.moderate"), RequiresStepUp]

    def post(self, request):
        body = _body(request)
        action = body.get("action")
        reason = str(body.get("reason") or "").strip()
        ids = body.get("job_ids")
        if action not in ACTIONS:
            return _fail("Action must be approve or reject.", "validation_error", status.HTTP_400_BAD_REQUEST, "action")
        if len(reason) < 3:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        if (not isinstance(ids, list) or not ids or len(ids) > MAX_JOBS
                or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids)):
            return _fail(f"Send 1 to {MAX_JOBS} job ids.", "validation_error", status.HTTP_400_BAD_REQUEST, "job_ids")
        new = ACTIONS[action]
        try:
            with transaction.atomic():
                jobs = list(Job.objects.select_for_update().filter(pk__in=set(ids)))
                if len(jobs) != len(set(ids)):
                    return _fail("One or more jobs were not found.", "not_found", status.HTTP_404_NOT_FOUND, "job_ids")
                for job in jobs:
                    before = {"status": job.status, "quality_state": job.quality_state}
                    job.status, job.quality_state = new["status"], new["quality_state"]
                    job.save(update_fields=["status", "quality_state"])
                    record_strict(request=request, action=f"job.bulk_{action}", target=f"job:{job.pk}",
                                  status_code=200, reason=reason[:500], before=before, after=dict(new))
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"action": action, "updated": len(jobs)})

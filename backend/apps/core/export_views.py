"""
Spec 01 task 8: export API.

POST /admin-api/exports/preview/        exports.run + kind permission   {kind, params} -> row count
POST /admin-api/exports/                exports.run + kind permission + step-up   {kind, params, reason}
GET  /admin-api/exports/                exports.run   my exports
GET  /admin-api/exports/<id>/link/      owner only    a signed link valid 15 minutes
GET  /admin-api/exports/<id>/download/?token=...   owner only, audited
"""
from __future__ import annotations

import hashlib
import io
import os

from django.db import transaction
from django.http import FileResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from apps.accounts.mfa import RequiresStepUp
from apps.core import approvals, exports, rbac
from apps.core.audit import AuditWriteFailed, record_strict
from apps.core.models import ExportJob
from apps.core.role_views import _audit_down, _body, _fail, _ok


class ExportRateThrottle(UserRateThrottle):
    """Each export is a full table scan: 5 requests per hour per user (REST_FRAMEWORK rate `admin_exports`)."""

    scope = "admin_exports"


def _row(j: ExportJob) -> dict:
    return {"id": j.pk, "kind": j.kind, "status": j.status, "row_count": j.row_count, "reason": j.reason,
            "approval_id": j.approval_id, "error": j.error, "created_at": j.created_at.isoformat(),
            "expires_at": j.expires_at.isoformat() if j.expires_at else None}


def _check_kind(request, body):
    kind = str(body.get("kind") or "")
    if kind not in exports.KINDS:
        return None, None, _fail("Unknown export kind.", "bad_kind", status.HTTP_400_BAD_REQUEST, "kind")
    params = body.get("params") or {}
    if not isinstance(params, dict):
        return None, None, _fail("params must be an object.", "bad_params", status.HTTP_400_BAD_REQUEST, "params")
    if not rbac.has_admin_permission(request.user, exports.KINDS[kind][0]):
        return None, None, _fail("You cannot export this data.", "not_allowed", status.HTTP_403_FORBIDDEN)
    return kind, params, None


class ExportPreviewView(APIView):
    permission_classes = [rbac.HasAdminPermission("exports.run")]

    def post(self, request):
        kind, params, err = _check_kind(request, _body(request))
        if err:
            return err
        n = exports.preview_count(kind, params)
        return _ok({"kind": kind, "rows": n, "needs_approval": n > exports.threshold(),
                    "threshold": exports.threshold()})


class ExportListCreateView(APIView):
    def get_permissions(self):
        perms = [rbac.HasAdminPermission("exports.run")()]
        if self.request.method == "POST":
            perms.append(RequiresStepUp())
        return perms

    def get_throttles(self):
        return [ExportRateThrottle()] if self.request.method == "POST" else super().get_throttles()

    def get(self, request):
        qs = ExportJob.objects.filter(requested_by=request.user)[:50]
        return _ok({"results": [_row(j) for j in qs]})

    def post(self, request):
        body = _body(request)
        kind, params, err = _check_kind(request, body)
        if err:
            return err
        reason = str(body.get("reason") or "").strip()
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        try:
            job = exports.request_export(user=request.user, kind=kind, params=params, reason=reason, request=request)
        except exports.TooManyPending:
            return _fail("You already have the maximum number of exports waiting or running. Wait for one to finish.",
                         "too_many_pending", status.HTTP_429_TOO_MANY_REQUESTS)
        except AuditWriteFailed:
            return _audit_down()
        except approvals.ApprovalError as e:
            return _fail(str(e), e.code, status.HTTP_403_FORBIDDEN)
        return _ok(_row(job), status.HTTP_201_CREATED)


def _own_job(request, job_id):
    return ExportJob.objects.filter(pk=job_id, requested_by=request.user).first()


class ExportLinkView(APIView):
    permission_classes = [rbac.HasAdminPermission("exports.run")]

    def get(self, request, job_id: int):
        job = _own_job(request, job_id)
        if job is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        if job.status != "done" or (job.expires_at and job.expires_at <= timezone.now()):
            return _fail("This export is not available.", "not_available", status.HTTP_409_CONFLICT)
        return _ok({"token": exports.make_link_token(job, request.user), "valid_seconds": exports.LINK_MAX_AGE})


class ExportDownloadView(APIView):
    permission_classes = [rbac.HasAdminPermission("exports.run")]

    def get(self, request, job_id: int):
        job = _own_job(request, job_id)
        data = exports.read_link_token(request.query_params.get("token", ""))
        if job is None or not data or data.get("job") != job.pk or data.get("user") != request.user.pk:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        if job.status != "done" or (job.expires_at and job.expires_at <= timezone.now()) \
                or not job.file_path or not os.path.exists(job.file_path):
            return _fail("This export has expired.", "expired", status.HTTP_410_GONE)
        try:
            plain = exports.read_export_bytes(job.file_path)  # decrypted only here
        except Exception:
            return _fail("This export cannot be read.", "unreadable", status.HTTP_410_GONE)
        try:
            with transaction.atomic():  # no audit row, no download
                record_strict(request=request, action="exports.download", target=f"export:{job.pk} {job.kind}",
                              result="allowed", status_code=200, reason=job.reason[:500],
                              after={"sha256": hashlib.sha256(plain).hexdigest(), "rows": job.row_count})
        except AuditWriteFailed:
            return _audit_down()
        return FileResponse(io.BytesIO(plain), as_attachment=True, filename=f"export-{job.pk}.csv",
                            content_type="text/csv")

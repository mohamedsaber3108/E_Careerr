"""M4.4: heavy admin work runs in the background (Celery) and has a status page.

    job = admin_jobs.enqueue("report.run", {"report_id": 3}, request=request)   # then redirect to job_url(job)

Kinds are registered with `register_kind(key, permission(s), runner)`. A runner gets (params, user) and returns a
`JobOutput(summary=..., filename=..., content_type=..., data=...)`; a file is optional. Built in:
  report.run          run a saved report to CSV or XLSX            reports.view
  reconciliation.csv  reconciliation exceptions as CSV             finance.manage + exports.run
  segment.preview     audience count of a segment definition       reports.view (used above SEGMENT_SYNC_USER_LIMIT users)

Rules, as for exports: files are encrypted at rest outside the media folder (exports.encrypt_bytes), only the
person who asked can open the job and download, the permission of the kind is checked again at download, the file
expires after EXPORT_TTL_HOURS, and queue / finish / download are audit rows.

shortcut: no per-user cap on queued jobs and no cancel button. Add both if the queue is ever abused.
"""
from __future__ import annotations

import csv
import io
import logging
import os
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core import exports
from apps.core.admin_upgrade import _role_ok, register_admin_view, register_page
from apps.core.audit import AuditWriteFailed, record, record_strict
from apps.core.models import AdminJob

logger = logging.getLogger(__name__)


@dataclass
class JobOutput:
    summary: dict
    filename: str = ""
    content_type: str = ""
    data: bytes = b""


KINDS: dict[str, tuple[tuple[str, ...], object]] = {}
LABELS = {"report.run": _("Report run"), "reconciliation.csv": _("Reconciliation CSV"),
          "segment.preview": _("Segment preview")}


def register_kind(key: str, permissions, runner) -> None:
    perms = (permissions,) if isinstance(permissions, str) else tuple(permissions)
    KINDS[key] = (perms, runner)


def may_run(request, kind: str) -> bool:
    return all(_role_ok(request, p) for p in KINDS[kind][0])


def sync_user_limit() -> int:
    return int(getattr(settings, "SEGMENT_SYNC_USER_LIMIT", 50000))


def segment_is_big() -> bool:
    """A segment preview counts over the user table; above this many users it goes to the background."""
    from django.contrib.auth import get_user_model

    return get_user_model().objects.filter(is_deleted=False).count() > sync_user_limit()


def job_url(job: AdminJob) -> str:
    return reverse("admin:admin_job_detail", args=[job.pk])


def enqueue(kind: str, params: dict, *, request) -> AdminJob:
    """Create the job and its audit row in one transaction, then start the Celery task after commit.

    Raises PermissionDenied when the user lacks the kind's permission and AuditWriteFailed when the audit row
    cannot be written (nothing is kept)."""
    if kind not in KINDS:
        raise ValueError(f"unknown admin job kind {kind}")
    if not may_run(request, kind):
        raise PermissionDenied
    with transaction.atomic():
        job = AdminJob.objects.create(kind=kind, params=params, requested_by=request.user)
        record_strict(request=request, action="admin_job.queued", target=f"admin_job:{job.pk} {kind}",
                      result="allowed", after={"params": _loggable(params)})
        job_id = job.pk
        from apps.core.tasks import run_admin_job

        transaction.on_commit(lambda: run_admin_job.delay(job_id))
    return job


def _loggable(params: dict) -> dict:
    return {k: (v if isinstance(v, (int, float, bool, str)) and len(str(v)) < 200 else "...") for k, v in params.items()}


def run(job_id: int) -> AdminJob:
    """Called by the Celery task. Safe to call twice: only a queued job starts."""
    with transaction.atomic():
        job = AdminJob.objects.select_for_update().select_related("requested_by").get(pk=job_id)
        if job.status != "queued":
            return job
        job.status, job.started_at = "running", timezone.now()
        job.save(update_fields=["status", "started_at"])
    try:
        out: JobOutput = KINDS[job.kind][1](job.params or {}, job.requested_by)
        job.result = out.summary
        if out.data:
            path = os.path.join(exports.export_dir(), f"admin-job-{job.pk}.bin")
            with open(path, "wb") as fh:
                fh.write(exports.encrypt_bytes(out.data))
            os.chmod(path, 0o600)
            job.file_path, job.file_name, job.content_type = path, out.filename[:120], out.content_type[:100]
        job.status = "done"
    except Exception as exc:
        logger.exception("admin_job_failed id=%s kind=%s", job.pk, job.kind)
        job.status, job.error = "failed", type(exc).__name__
        from apps.core.admin_notifications import raise_notification

        raise_notification(category="health", severity="warning", title=f"Background job {job.pk} failed ({job.kind})",
                           dedupe_key=f"admin_job:{job.pk}:failed", entity_ref=f"admin_job:{job.pk}")
    job.finished_at = timezone.now()
    job.save()
    record(actor=job.requested_by, action="admin_job.finished", target=f"admin_job:{job.pk} {job.kind}",
           result="allowed" if job.status == "done" else "error", reason=job.error)
    return job


# ── runners ───────────────────────────────────────────────────────────────────
def _run_report(params, user) -> JobOutput:
    from apps.analytics import reports
    from apps.analytics.models import SavedReport

    report = SavedReport.objects.get(pk=params["report_id"])
    if params.get("format") == "xlsx":
        return JobOutput({"report": report.name}, f"report-{report.pk}.xlsx", reports.XLSX_TYPE, reports.render_xlsx(report))
    return JobOutput({"report": report.name}, f"report-{report.pk}.csv", "text/csv",
                     reports.render_csv(report).encode("utf-8"))


def _run_reconciliation(params, user) -> JobOutput:
    from apps.payments import analytics
    from apps.payments.models import FinancialAuditLog

    data = analytics.reconcile(provider_verify=bool(params.get("provider_verify")))
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(analytics.EXPORT_COLUMNS)
    for e in data["all_exceptions"]:
        writer.writerow([exports.safe_cell(e.get(c, "")) for c in analytics.EXPORT_COLUMNS])
    FinancialAuditLog.objects.create(actor=user, action="reconciliation.exported", entity_type="Reconciliation",
                                     entity_ref=timezone.now().date().isoformat(),
                                     after={"rows": len(data["all_exceptions"]), "counts": data["counts"]})
    return JobOutput({"rows": len(data["all_exceptions"])}, "usam-reconciliation.csv", "text/csv",
                     buf.getvalue().encode("utf-8"))


def _run_segment_preview(params, user) -> JobOutput:
    from apps.analytics import segments

    info = segments.preview(params["definition"])
    return JobOutput({"count": info["count"], "counted_at": info["counted_at"]})


register_kind("report.run", "reports.view", _run_report)
register_kind("reconciliation.csv", ("finance.manage", "exports.run"), _run_reconciliation)
register_kind("segment.preview", "reports.view", _run_segment_preview)


# ── pages ─────────────────────────────────────────────────────────────────────
def _ctx(request, title, **extra):
    return {**admin.site.each_context(request), "title": title, **extra}


def _expired(job: AdminJob) -> bool:
    return bool(job.finished_at and job.file_path and
                timezone.now() > job.finished_at + timedelta(hours=exports.ttl_hours()))


def _mine(request, pk: int) -> AdminJob:
    job = AdminJob.objects.filter(pk=pk, requested_by=request.user).first()
    if job is None:
        raise Http404
    return job


def jobs_list(request):
    jobs = list(AdminJob.objects.filter(requested_by=request.user)[:50])
    for j in jobs:
        j.label = LABELS.get(j.kind, j.kind)
    return TemplateResponse(request, "admin/core/admin_jobs.html", _ctx(request, _("Background jobs"), jobs=jobs))


def job_detail(request, pk: int):
    job = _mine(request, pk)
    expired = _expired(job)
    ctx = _ctx(request, LABELS.get(job.kind, job.kind), job=job, active=job.status in ("queued", "running"),
               can_download=job.status == "done" and bool(job.file_path) and not expired, expired=expired,
               list_url=reverse("admin:admin_jobs"))
    return TemplateResponse(request, "admin/core/admin_job.html", ctx)


def job_download(request, pk: int):
    job = _mine(request, pk)
    if job.kind not in KINDS or not may_run(request, job.kind):
        raise PermissionDenied
    if job.status != "done" or not job.file_path or _expired(job):
        raise Http404
    try:
        data = exports.read_export_bytes(job.file_path)
    except OSError:
        raise Http404
    try:
        with transaction.atomic():
            record_strict(request=request, action="admin_job.download", target=f"admin_job:{job.pk} {job.kind}",
                          result="allowed", reason="background job file download")
    except AuditWriteFailed:
        return HttpResponse("The download was not started because the audit log is unavailable.", status=503)
    resp = HttpResponse(data, content_type=job.content_type or "application/octet-stream")
    resp["Content-Disposition"] = f'attachment; filename="{job.file_name or "result"}"'
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Cache-Control"] = "private, no-store"
    return resp


def started(request, job: AdminJob):
    """Flash message and redirect target after queueing a job."""
    messages.info(request, _("This is heavy work, so it runs in the background. This page shows when it is done."))
    return HttpResponseRedirect(job_url(job))


register_admin_view("jobs/", jobs_list, name="admin_jobs", permission="*")
register_admin_view("jobs/<int:pk>/", job_detail, name="admin_job_detail", permission="*")
register_admin_view("jobs/<int:pk>/download/", job_download, name="admin_job_download", permission="*")
register_page("monitoring", title_en="Background jobs", title_ar="المهام الخلفية", icon="pending_actions",
              url_name="admin:admin_jobs", permission="reports.view")

"""Report builder page (master spec 10.6): choose a dataset, columns or metrics, grouping, window and chart; preview
with an Unfold chart; save as a template; request the file through the governed export (CSV, and PDF from the
same governed file); run history with status. Rules for the data are in apps/analytics/report_builder.py.
"""
from __future__ import annotations

import json
import os

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.analytics import report_builder, report_exports
from apps.analytics.admin_pages import register_admin_view, register_page
from apps.analytics.models import ReportRun, SavedReport
from apps.core import approvals, exports
from apps.core.admin_exports import _available, _step_up_error, needs_code
from apps.core.admin_upgrade import _role_ok
from apps.core.audit import AuditWriteFailed, record_strict

HISTORY = 25


def _spec_from(data) -> dict:
    get = data.getlist if hasattr(data, "getlist") else (lambda k: data.get(k) or [])
    return {"dataset": data.get("dataset", ""), "group_by": data.get("group_by", ""), "metrics": get("metrics"),
            "columns": get("columns"), "days": data.get("days") or 30, "chart": data.get("chart") or "none"}


def _allowed(request) -> dict:
    return {k: v for k, v in report_builder.catalogue().items() if _role_ok(request, v["permission"])}


def _history(request):
    rows = []
    for run in ReportRun.objects.filter(requested_by=request.user).select_related("export_job")[:HISTORY]:
        job = run.export_job
        rows.append({"run": run, "status": job.status if job else "-", "rows": job.row_count if job else 0,
                     "job_url": reverse("admin:export_job", args=[job.pk]) if job else "",
                     "pdf_ok": bool(job and _available(job))})
    return rows


def _report_builder(request):
    from apps.core.models import ExportJob  # noqa: F401  (the export tables must exist: gate)

    allowed = _allowed(request)
    saved = SavedReport.objects.exclude(spec={}).order_by("name")
    spec = {"dataset": next(iter(allowed), ""), "group_by": "", "metrics": [], "columns": [], "days": 30, "chart": "none"}
    saved_obj = saved.filter(pk=request.GET.get("report") or request.POST.get("report") or 0).first()
    if saved_obj is not None:
        spec = {**spec, **saved_obj.spec}
    elif request.GET.get("dataset") in allowed:
        spec["dataset"] = request.GET["dataset"]
    built, error, chart_json = None, "", ""
    if request.method == "POST":
        spec = _spec_from(request.POST)
        action = request.POST.get("action")
        try:
            clean = report_builder.clean_spec(spec)
            if clean["dataset"] not in allowed:
                raise PermissionDenied
            spec = clean
        except report_builder.ReportError as exc:
            error = str(_("The report choices are not valid (%(code)s).") % {"code": exc.args[0]})
        if not error and action == "preview":
            built = report_builder.build(spec)
        elif not error and action == "save":
            name = (request.POST.get("name") or "").strip()[:120]
            if not name:
                error = str(_("Give the report a name."))
            else:
                try:
                    with transaction.atomic():
                        obj = SavedReport.objects.filter(name=name).first() or SavedReport(
                            name=name, created_by=request.user, dashboards=[])
                        obj.spec = spec
                        obj.days = min(spec["days"], 365)
                        obj.save()
                        record_strict(request=request, action="analytics.report.save", target=f"report:{obj.pk} {obj.name}",
                                      after={"spec": spec})
                except AuditWriteFailed:
                    error = str(_("The change was not saved because the audit log is unavailable."))
                else:
                    messages.success(request, _("Report template saved."))
                    return HttpResponseRedirect(f"{reverse('admin:analytics_report_builder')}?report={obj.pk}")
        elif not error and action == "export":
            error = _request_export(request, spec, saved_obj)
            if not error:
                return HttpResponseRedirect(reverse("admin:analytics_report_builder"))
    elif saved_obj is not None and spec.get("dataset") in allowed:
        try:
            built = report_builder.build(spec)
        except report_builder.ReportError:
            built = None
    if built and built.get("chart"):
        chart_json = json.dumps(built["chart"])
    ctx = {**admin.site.each_context(request), "title": _("Report builder"), "catalogue": allowed,
           "catalogue_json": json.dumps(allowed), "spec": spec, "built": built, "chart_json": chart_json,
           "error": error, "saved": saved, "saved_obj": saved_obj, "history": _history(request),
           "needs_code": needs_code(request), "can_run": _role_ok(request, "exports.run"),
           "list_url": reverse("admin:analytics_savedreport_changelist")}
    return TemplateResponse(request, "admin/analytics/report_builder.html", ctx)


def _request_export(request, spec, saved_obj) -> str:
    """Governed export: reason, authenticator code, masking, watermark, approval above the threshold, audit."""
    if not _role_ok(request, "exports.run"):
        raise PermissionDenied
    reason = (request.POST.get("reason") or "").strip()
    if len(reason) < 5:
        return str(_("Write the reason for this export (at least 5 characters)."))
    err = _step_up_error(request)
    if err:
        return str(err)
    title = (request.POST.get("title") or (saved_obj.name if saved_obj else "") or "Report")[:160]
    try:
        with transaction.atomic():
            job = exports.request_export(user=request.user, kind=report_exports.KIND_PREFIX + spec["dataset"],
                                         params={"spec": spec, "title": title}, reason=reason, request=request)
            ReportRun.objects.create(report=saved_obj, title=title, spec=spec, requested_by=request.user,
                                     export_job=job)
    except exports.TooManyPending:
        return str(_("You already have the maximum number of exports waiting or running. Wait for one to finish."))
    except approvals.ApprovalError as exc:
        return str(exc)
    except AuditWriteFailed:
        return str(_("The export was not created because the audit log could not be written. Try again."))
    if job.status == "awaiting_approval":
        messages.info(request, _("This export is large, so a second person must approve it first."))
    else:
        messages.success(request, _("The report was queued. The file is masked and watermarked."))
    return ""


def _report_pdf(request, run_id: int):
    """PDF of a finished run, made from the governed file. Owner only, audited like a download."""
    if request.method != "POST":
        raise Http404
    run = ReportRun.objects.select_related("export_job").filter(pk=run_id, requested_by=request.user).first()
    job = run.export_job if run else None
    if job is None or not _available(job) or not os.path.exists(job.file_path):
        raise Http404
    if not _role_ok(request, "exports.run"):
        raise PermissionDenied
    header, rows = report_exports.read_file_table(job.file_path)
    ds = run.spec.get("dataset", "")
    meta = [f"Scope: {report_builder.DATASETS.get(ds, {}).get('label', ds)}, last {run.spec.get('days', '')} days",
            f"Generated: {(job.finished_at or run.created_at).isoformat()}",
            f"Data freshness: as of generation time. Rows: {len(rows)}",
            f"Exported by {request.user.email} (export {job.pk})."]
    try:
        with transaction.atomic():
            record_strict(request=request, action="exports.download", target=f"export:{job.pk} {job.kind}",
                          result="allowed", status_code=200, reason=job.reason[:500],
                          after={"format": "pdf", "rows": len(rows)})
    except AuditWriteFailed:
        messages.error(request, _("The download was not started because the audit log could not be written."))
        return HttpResponseRedirect(reverse("admin:analytics_report_builder"))
    pdf = report_builder.render_pdf(run.title, header, rows, meta)
    resp = HttpResponse(pdf, content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="report-{run.pk}.pdf"'
    return resp


register_admin_view("analytics-reports/", _report_builder, name="analytics_report_builder", permission="reports.view")
register_admin_view("analytics-reports/<int:run_id>/pdf/", _report_pdf, name="analytics_report_pdf",
                    permission="reports.view")
register_page("monitoring", title_en="Report builder", title_ar="منشئ التقارير", icon="bar_chart",
              url_name="admin:analytics_report_builder", permission="reports.view")

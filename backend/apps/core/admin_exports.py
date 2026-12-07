"""Admin export governance (spec 01 req 8.1, master spec 21.2) for the Django admin.

Every export from a changelist goes through apps/core/exports.py (core.ExportJob):
reason required, preview row count, authenticator code (step-up), masked columns, watermark line, async build,
expiring signed download link, approval request above the threshold, an audit row for request and download.

Pages (site level, registered below):
  /admin/export-job/<id>/       status, approval, download link, revoke   (exports.run)
  /admin/export-download/<id>/  signed link, owner only, audited          (exports.run)

The changelist export action is routed here by `governed_export` (see the "Lead: add" lines in the task reply).
"""
from __future__ import annotations

import hashlib
import io
import logging
import os

from django.apps import apps as django_apps
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import models, transaction
from django.http import FileResponse, Http404, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.core import approvals, exports
from apps.core.admin_upgrade import SENSITIVE_ALLOW, _role_ok, is_sensitive, register_admin_view
from apps.core.audit import AuditWriteFailed, record_strict
from apps.core.models import ExportJob

logger = logging.getLogger(__name__)

KIND = "admin_model"
MAX_ROWS = 100_000  # shortcut: pks are stored in the job row; past this a streaming query would be needed
PHONE_HINTS = ("phone", "mobile", "whatsapp", "tel")
HIDE_HINTS = ("address", "national_id", "passport", "birth", "ssn")


# ── per-dataset permission (master spec 21.2) ────────────────────────────────
# An export of a model needs ALL of: exports.run (ModelAdmin.has_export_permission), the model's view code
# (codes_for(model)[0]) and, for sensitive datasets, one extra code:
#   area payments (payments app, core.SubscriptionPlan/UserSubscription/CompanySubscription) -> finance.view
#   area legal (legal app, accounts.DataExportRequest, accounts.AccountDeletionRequest)       -> support.tickets
#   datasets that identify a person (accounts.User and the other apps below)                  -> users.manage
# The same codes are checked again when the file is downloaded, so a revoked role cannot fetch an old file.
PERSONAL_DATA_APPS = {
    "accounts", "account", "users", "profiles", "resume", "career", "assessment", "interviews",
    "outreach", "emails", "notifications", "rashid", "socialaccount",
}
PERSONAL_DATA_MODELS = {"jobs.BusinessContact", "core.GitHubConnection", "core.PortfolioAnalysis",
                        "core.AdminUserNote", "core.UserSubscription"}


def extra_export_code(model) -> str | None:
    from apps.core.admin_upgrade import area_of

    area = area_of(model)
    if area == "payments":
        return "finance.view"
    if area == "legal":
        return "support.tickets"
    if model._meta.app_label in PERSONAL_DATA_APPS or model._meta.label in PERSONAL_DATA_MODELS:
        return "users.manage"
    return None


def required_export_codes(model) -> list[str]:
    from apps.core.admin_upgrade import codes_for

    codes = ["exports.run", codes_for(model)[0]]
    extra = extra_export_code(model)
    if extra and extra not in codes:
        codes.append(extra)
    return codes


def missing_export_codes(request, model) -> list[str]:
    return [c for c in required_export_codes(model) if not _role_ok(request, c)]


def _extra_codes_ok(request, job) -> bool:
    label = (job.params or {}).get("model")
    if job.kind != KIND or not label:
        return True
    try:
        return not missing_export_codes(request, django_apps.get_model(label))
    except LookupError:
        return False


# ── columns, masking, rows ───────────────────────────────────────────────────
def export_fields(model) -> list:
    """Concrete columns of the model without secrets (the same rule as the admin forms)."""
    label = model._meta.label
    return [f for f in model._meta.concrete_fields
            if not is_sensitive(model, f.name) and (label, f.name) not in SENSITIVE_ALLOW]


def mask_cell(field, value):
    """Sensitive personal columns are masked: e-mail keeps its first letter and domain, phone keeps two digits."""
    if value in (None, ""):
        return value
    name = field.name.lower()
    if "email" in name or isinstance(field, models.EmailField):
        return exports.mask_email(str(value)) or "***"
    if any(h in name for h in PHONE_HINTS):
        digits = "".join(ch for ch in str(value) if ch.isdigit())
        return "***" + digits[-2:] if digits else "***"
    if name in ("ip", "ip_address") or name.endswith("_ip") or any(h in name for h in HIDE_HINTS):
        return "***"
    return value


def _cell(field, obj):
    value = mask_cell(field, field.value_from_object(obj))
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)[:2000]


def _model_of(params):
    model = django_apps.get_model(params["model"])
    if model not in admin.site._registry:  # only models that the admin shows can be exported
        raise LookupError(params["model"])
    return model


def _qs(params):
    model = _model_of(params)
    return model._default_manager.filter(pk__in=params.get("pks") or []).order_by("pk")


def _rows(qs):
    fields = export_fields(qs.model)
    yield [f.name for f in fields]
    for obj in qs.iterator():
        yield [_cell(f, obj) for f in fields]


# The worker needs this registration: core/admin.py imports this module (Django loads it in every process).
exports.KINDS[KIND] = ("exports.run", _qs, _rows)


# ── the export step used by the changelist ───────────────────────────────────
def _step_up_error(request) -> str | None:
    from apps.accounts import mfa

    if not mfa.mfa_required_setting():
        return None
    d = mfa.get_device(request.user)
    if d is None or not d.confirmed:
        return _("Set up two-step sign-in first.")
    if d.stepup_until and d.stepup_until > timezone.now():
        return None
    code = (request.POST.get("code") or "").strip()
    if not code:
        return _("Enter your authenticator code to confirm.")
    if not mfa.verify_code(d, code, request=request, context="step_up").ok:
        return _("The code was not accepted.")
    d.refresh_from_db()
    mfa.open_step_up(d)
    return None


def needs_code(request) -> bool:
    from apps.accounts import mfa

    if not mfa.mfa_required_setting():
        return False
    d = mfa.get_device(request.user)
    return not (d and d.confirmed and d.stepup_until and d.stepup_until > timezone.now())


def governed_export(request, ma, queryset=None):
    """Preview page and request for one changelist export. Called by ModelAdmin.export_action/export_admin_action."""
    if not ma.has_export_permission(request):
        raise PermissionDenied
    model = ma.model
    missing = missing_export_codes(request, model)
    if missing:
        raise PermissionDenied
    posted = request.method == "POST"
    selected = request.POST.getlist("export_items") if posted else []
    explicit = queryset is not None or bool(selected)  # chosen rows travel with the form, a filtered list does not
    if queryset is None:
        if selected:
            queryset = ma.get_queryset(request).filter(pk__in=selected)
        else:
            queryset = ma.get_export_queryset(request)
    pks = list(queryset.values_list("pk", flat=True)[:MAX_ROWS + 1])
    too_big = len(pks) > MAX_ROWS
    count = min(len(pks), MAX_ROWS)
    pks = pks[:MAX_ROWS]
    needs_approval = count > exports.threshold()
    error = ""
    if posted and request.POST.get("usam_confirm") and not too_big:
        reason = (request.POST.get("reason") or "").strip()
        if len(reason) < 5:
            error = _("Write the reason for this export (at least 5 characters).")
        elif not pks:
            error = _("There is nothing to export.")
        else:
            error = _step_up_error(request) or ""
        if not error:
            try:
                job = exports.request_export(
                    user=request.user, kind=KIND, request=request, reason=reason,
                    params={"model": model._meta.label, "pks": pks, "query": request.META.get("QUERY_STRING", "")[:500]})
            except exports.TooManyPending:
                error = _("You already have the maximum number of exports waiting or running. Wait for one to finish.")
            except approvals.ApprovalError as exc:
                error = str(exc)
            except AuditWriteFailed:
                error = _("The export was not created because the audit log could not be written. Try again.")
            else:
                if job.status == "awaiting_approval":
                    messages.info(request, _("This export is large, so a second person must approve it first."))
                else:
                    messages.success(request, _("The export was queued. The file is masked and watermarked."))
                return HttpResponseRedirect(reverse("admin:export_job", args=[job.pk]))
    opts = model._meta
    context = {
        **ma.admin_site.each_context(request),
        "title": _("Export %(name)s") % {"name": opts.verbose_name_plural},
        "opts": opts, "count": count, "too_big": too_big, "max_rows": MAX_ROWS, "threshold": exports.threshold(),
        "needs_approval": needs_approval, "needs_code": needs_code(request), "error": error,
        "export_items": pks if explicit else [],
        "columns": [f.name for f in export_fields(model)],
        "ttl_hours": exports.ttl_hours(), "link_minutes": exports.LINK_MAX_AGE // 60,
        "form_action": reverse(f"admin:{opts.app_label}_{opts.model_name}_export") + (
            "?" + request.META["QUERY_STRING"] if request.META.get("QUERY_STRING") else ""),
        "reason": request.POST.get("reason", ""),
        "back_url": reverse(f"admin:{opts.app_label}_{opts.model_name}_changelist"),
    }
    return TemplateResponse(request, "admin/core/export_confirm.html", context)


# ── job page, signed link, download ──────────────────────────────────────────
def _job_for(request, job_id: int) -> ExportJob:
    job = ExportJob.objects.select_related("requested_by", "approval").filter(pk=job_id).first()
    if job is None:
        raise Http404
    if job.requested_by_id != request.user.pk and not _role_ok(request, "roles.manage"):
        raise Http404  # somebody else's export does not exist for you (a Super Admin may look and revoke)
    return job


def _available(job) -> bool:
    return bool(job.status == "done" and job.file_path and os.path.exists(job.file_path)
                and not (job.expires_at and job.expires_at <= timezone.now()))


def export_job_view(request, job_id: int):
    job = _job_for(request, job_id)
    link = ""
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "link" and job.requested_by_id == request.user.pk:
            if not _available(job):
                messages.error(request, _("This export is not available."))
            else:
                token = exports.make_link_token(job, request.user)
                link = reverse("admin:export_download", args=[job.pk]) + "?token=" + token
        elif action == "revoke" and job.status in exports.ACTIVE_STATUSES + ("done",):
            try:
                with transaction.atomic():
                    before = {"status": job.status}
                    path = job.file_path
                    job.status, job.file_path, job.expires_at = "expired", "", timezone.now()
                    job.save(update_fields=["status", "file_path", "expires_at"])
                    record_strict(request=request, action="exports.revoke", target=f"export:{job.pk} {job.kind}",
                                  result="allowed", reason=(request.POST.get("reason") or "revoked")[:500],
                                  before=before, after={"status": "expired"})
                if path and os.path.exists(path):
                    os.remove(path)
                messages.success(request, _("The export was revoked and its file removed."))
            except AuditWriteFailed:
                messages.error(request, _("The change was not saved because the audit log could not be written."))
            return HttpResponseRedirect(reverse("admin:export_job", args=[job.pk]))
    job.refresh_from_db()
    context = {
        **admin.site.each_context(request), "title": _("Export %(id)s") % {"id": job.pk}, "job": job,
        "available": _available(job), "link": link, "mine": job.requested_by_id == request.user.pk,
        "can_revoke": job.status in exports.ACTIVE_STATUSES + ("done",),
        "approval": job.approval, "link_minutes": exports.LINK_MAX_AGE // 60,
        "params_model": (job.params or {}).get("model", ""),
    }
    return TemplateResponse(request, "admin/core/export_job.html", context)


def export_download_view(request, job_id: int):
    job = ExportJob.objects.filter(pk=job_id, requested_by=request.user).first()
    data = exports.read_link_token(request.GET.get("token", ""))
    if job is None or not data or data.get("job") != job.pk or data.get("user") != request.user.pk:
        raise Http404
    if not _available(job):
        return TemplateResponse(request, "admin/core/export_job.html", {
            **admin.site.each_context(request), "title": _("Export %(id)s") % {"id": job.pk}, "job": job,
            "available": False, "expired": True, "mine": True, "can_revoke": False, "approval": job.approval,
            "link_minutes": exports.LINK_MAX_AGE // 60, "params_model": (job.params or {}).get("model", ""),
        }, status=410)
    if not _extra_codes_ok(request, job):
        raise Http404
    try:
        plain = exports.read_export_bytes(job.file_path)  # decrypted only here (old plaintext files pass through)
    except Exception:
        logger.exception("export_unreadable job=%s", job.pk)
        raise Http404
    digest = hashlib.sha256(plain)
    try:
        with transaction.atomic():  # no audit row, no download
            record_strict(request=request, action="exports.download", target=f"export:{job.pk} {job.kind}",
                          result="allowed", status_code=200, reason=job.reason[:500],
                          after={"sha256": digest.hexdigest(), "rows": job.row_count})
    except AuditWriteFailed:
        messages.error(request, _("The download was not started because the audit log could not be written."))
        return HttpResponseRedirect(reverse("admin:export_job", args=[job.pk]))
    return FileResponse(io.BytesIO(plain), as_attachment=True, filename=f"export-{job.pk}.csv",
                        content_type="text/csv")


register_admin_view("export-job/<int:job_id>/", export_job_view, name="export_job", permission="exports.run")
register_admin_view("export-download/<int:job_id>/", export_download_view, name="export_download",
                    permission="exports.run")

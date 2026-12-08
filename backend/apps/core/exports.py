"""
Spec 01 task 8: controlled exports.

- A reason is required. A preview count is shown before anything runs.
- Sensitive columns are masked (emails keep the first letter and the domain; no phones, no passwords).
- The file starts with a watermark line: who, when, export id.
- The file expires (EXPORT_TTL_HOURS, default 24) and the download link is a signed token valid 15 minutes.
- Above EXPORT_APPROVAL_THRESHOLD rows (default 1000) a second person must approve (approvals.py).
- Every request, approval and download is in the audit log.
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import logging
import os
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.utils import timezone

from apps.core import approvals
from apps.core.audit import record_strict
from apps.core.models import ExportJob

logger = logging.getLogger(__name__)

LINK_SALT = "core.export.link"
LINK_MAX_AGE = 900
ENC_MAGIC = b"USAMENC1:"  # files without this prefix are old plaintext exports and still download


# ── encryption at rest (master spec 21.2) ────────────────────────────────────
def _fernet():
    """Fernet from FIELD_ENCRYPTION_KEY; when it is not a valid Fernet key (or empty) a key is derived from it
    (or from SECRET_KEY) with SHA-256. shortcut: no key rotation; a changed key makes older files unreadable."""
    from cryptography.fernet import Fernet

    raw = str(getattr(settings, "FIELD_ENCRYPTION_KEY", "") or "")
    if raw:
        try:
            return Fernet(raw.encode())
        except ValueError:
            pass
    seed = (raw or str(settings.SECRET_KEY)).encode()
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"usam.export.v1" + seed).digest()))


def encrypt_bytes(data: bytes) -> bytes:
    return ENC_MAGIC + _fernet().encrypt(data)


def read_export_bytes(path: str) -> bytes:
    """Plain bytes of an export file. Old unencrypted files are returned as they are."""
    with open(path, "rb") as fh:
        blob = fh.read()
    if not blob.startswith(ENC_MAGIC):
        return blob
    return _fernet().decrypt(blob[len(ENC_MAGIC):])


# ── unusual volume alert (master spec 21.2) ──────────────────────────────────
def alert_rows() -> int:
    return int(getattr(settings, "ADMIN_EXPORT_ALERT_ROWS", 20000))


def alert_count() -> int:
    return int(getattr(settings, "ADMIN_EXPORT_ALERT_COUNT", 10))


def check_unusual_volume(user) -> bool:
    """One staff user: more than ADMIN_EXPORT_ALERT_ROWS rows or ADMIN_EXPORT_ALERT_COUNT exports in the last 24 h
    raises one deduped high security notification and an audit row that the security summary reads."""
    if user is None:
        return False
    try:
        from django.db.models import Count, Sum

        from apps.core.admin_notifications import raise_notification
        from apps.core.audit import record

        since = timezone.now() - timedelta(hours=24)
        agg = ExportJob.objects.filter(requested_by=user, created_at__gte=since).exclude(status="failed") \
            .aggregate(n=Count("id"), rows=Sum("row_count"))
        n, rows = agg["n"] or 0, agg["rows"] or 0
        if n <= alert_count() and rows <= alert_rows():
            return False
        title = f"Unusual export volume by {user.email}"
        raise_notification(
            category="security", severity="high", title=title,
            body=f"{n} exports and {rows} rows in the last 24 hours (limits: {alert_count()} exports, "
                 f"{alert_rows()} rows).",
            dedupe_key=f"export-volume:{user.pk}", entity_ref=f"user:{user.pk}")
        record(actor=user, action="exports.volume_alert", target=f"user:{user.pk}", result="allowed",
               reason="unusual export volume", after={"exports_24h": n, "rows_24h": rows})
        return True
    except Exception:
        logger.exception("export_volume_check_failed")
        return False


def threshold() -> int:
    return int(getattr(settings, "EXPORT_APPROVAL_THRESHOLD", 1000))


def ttl_hours() -> int:
    return int(getattr(settings, "EXPORT_TTL_HOURS", 24))


def mask_email(value: str) -> str:
    if not value or "@" not in value:
        return ""
    name, domain = value.split("@", 1)
    return f"{name[:1]}***@{domain}"


def _users_qs(params):
    from django.contrib.auth import get_user_model

    qs = get_user_model().objects.all().order_by("pk")
    if params.get("role"):
        qs = qs.filter(role=params["role"])
    return qs


def _users_rows(qs):
    yield ["id", "email_masked", "role", "is_active", "date_joined"]
    for u in qs.iterator():
        yield [u.pk, mask_email(u.email), u.role, u.is_active, u.date_joined.isoformat()]


def _jobs_qs(params):
    from apps.jobs.models import Job

    qs = Job.objects.all().order_by("pk")
    if params.get("quality_state"):
        qs = qs.filter(quality_state=params["quality_state"])
    return qs


def _jobs_rows(qs):
    yield ["id", "title", "company", "quality_state", "created_at"]
    for j in qs.iterator():
        yield [j.pk, j.title, getattr(j.company, "name", "") if getattr(j, "company_id", None) else "",
               getattr(j, "quality_state", ""), j.created_at.isoformat()]


# kind -> (permission needed besides exports.run, queryset builder, row writer)
KINDS = {
    "users": ("users.manage", _users_qs, _users_rows),
    "jobs": ("jobs.moderate", _jobs_qs, _jobs_rows),
}


def preview_count(kind: str, params: dict) -> int:
    return KINDS[kind][1](params or {}).count()


def export_dir() -> str:
    """Export files live OUTSIDE the served media folder (nginx serves /media/ to everybody).

    settings.EXPORT_ROOT must not be under MEDIA_ROOT. The only way to a file is ExportDownloadView.
    """
    path = str(settings.EXPORT_ROOT)
    media = os.path.realpath(str(settings.MEDIA_ROOT))
    if os.path.realpath(path) == media or os.path.realpath(path).startswith(media + os.sep):
        raise RuntimeError("EXPORT_ROOT must not be inside MEDIA_ROOT (the media folder is public).")
    os.makedirs(path, mode=0o700, exist_ok=True)
    return path


def safe_cell(value):
    """Spreadsheet formula injection: a text cell that starts with = + - @ (or a tab/CR) gets a leading apostrophe."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def run_export(job_id: int) -> ExportJob:
    job = ExportJob.objects.select_related("requested_by").get(pk=job_id)
    if job.status not in ("queued", "running"):
        return job
    job.status = "running"
    job.save(update_fields=["status"])
    try:
        _perm, build_qs, writer = KINDS[job.kind]
        qs = build_qs(job.params or {})
        path = os.path.join(export_dir(), f"export-{job.pk}.csv")
        count = 0
        who = job.requested_by.email if job.requested_by_id else "unknown"
        buf = io.StringIO(newline="")
        w = csv.writer(buf)
        w.writerow([f"# Confidential. Exported by {who} at {timezone.now().isoformat()} (export {job.pk})."])
        for i, row in enumerate(writer(qs)):
            w.writerow([safe_cell(c) for c in row])
            count += 1 if i else 0
        plain = buf.getvalue().encode("utf-8")
        with open(path, "wb") as fh:  # encrypted at rest; the sha256 of the plaintext stays in the job for audit
            fh.write(encrypt_bytes(plain))
        os.chmod(path, 0o600)
        job.params = {**(job.params or {}), "sha256": hashlib.sha256(plain).hexdigest()}
        job.file_path, job.row_count, job.status = path, count, "done"
        job.expires_at = timezone.now() + timedelta(hours=ttl_hours())
    except Exception as exc:
        job.status, job.error = "failed", type(exc).__name__
        from apps.core.admin_notifications import raise_notification

        raise_notification(category="health", severity="warning", title=f"Export {job.pk} failed",
                           dedupe_key=f"export:{job.pk}:failed", entity_ref=f"export:{job.pk}")
    job.finished_at = timezone.now()
    job.save()
    return job


def start(job: ExportJob) -> None:
    """Queue the build AFTER the surrounding transaction commits, so a worker never sees an old status."""
    from apps.core.tasks import run_export_job

    job_id = job.pk
    transaction.on_commit(lambda: run_export_job.delay(job_id))


ACTIVE_STATUSES = ("awaiting_approval", "queued", "running")


def max_pending() -> int:
    return int(getattr(settings, "EXPORT_MAX_PENDING", 3))


class TooManyPending(Exception):
    pass


def request_export(*, user, kind: str, params: dict, reason: str, request=None) -> ExportJob:
    """Create the job, its approval (if large) and its audit row in ONE transaction.

    Raises TooManyPending past the per-user cap, AuditWriteFailed when the audit row cannot be written
    (nothing is kept), and approvals.ApprovalError.
    """
    count = preview_count(kind, params)
    with transaction.atomic():
        if ExportJob.objects.filter(requested_by=user, status__in=ACTIVE_STATUSES).count() >= max_pending():
            raise TooManyPending
        job = ExportJob.objects.create(kind=kind, params=params, reason=reason[:500], requested_by=user,
                                       row_count=count, status="queued")
        if count > threshold():
            job.status = "awaiting_approval"
            job.approval = approvals.create_request(
                user=user, action="export.large", payload={"export_id": job.pk},
                summary=f"Export {kind}: {count} rows. Reason: {reason[:120]}", request=request)
            job.save(update_fields=["status", "approval"])
        record_strict(request=request, actor=user, action="exports.request", target=f"export:{job.pk} {kind}",
                      result="allowed", reason=reason[:500], after={"rows": count, "status": job.status})
        if job.status == "queued":
            start(job)
    check_unusual_volume(user)
    return job


def _execute_large(req) -> dict:
    job = ExportJob.objects.get(pk=req.payload["export_id"])
    job.status = "queued"
    job.save(update_fields=["status"])
    start(job)  # on_commit: the worker starts after the approval is saved as executed
    return {"export_id": job.pk}


approvals.register(approvals.ApprovalAction(
    key="export.large", request_permission="exports.run", approve_permission="exports.run",
    execute=_execute_large, risk="high"))


def make_link_token(job: ExportJob, user) -> str:
    return signing.dumps({"job": job.pk, "user": user.pk}, salt=LINK_SALT)


def read_link_token(token: str):
    try:
        return signing.loads(token, salt=LINK_SALT, max_age=LINK_MAX_AGE)
    except signing.BadSignature:
        return None

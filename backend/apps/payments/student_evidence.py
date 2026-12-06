"""
Student verification evidence (spec 07 R4): one private file per request.

- PDF, JPG or PNG only. The type comes from the first bytes of the file, never from its name or declared type.
- At most 5 MB. `check_declared_size` reads only the Content-Length header, so an oversize request is refused
  before the body is parsed or buffered.
- Stored under EXPORT_ROOT/student_evidence (never under /media, which is public) with a random name.
  `StudentVerification.evidence_ref` holds `upload:<random name>`. No migration: the ref field already exists.
- The only way to read a file is the staff download view (pricing.manage, audited).
- A daily task deletes the file of a rejected request 90 days after the decision, and of an approved request
  90 days after it expired. It does nothing while the `promotions` switch is off.
"""
from __future__ import annotations

import os
import re
import secrets
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

MAX_BYTES = 5 * 1024 * 1024
ENVELOPE = 64 * 1024  # multipart boundaries and the institution field
RETENTION_DAYS = 90
PREFIX = "upload:"
_NAME = re.compile(r"^[0-9a-f]{32}\.(pdf|jpg|png)$")
TYPES = {"pdf": "application/pdf", "jpg": "image/jpeg", "png": "image/png"}


class EvidenceError(Exception):
    def __init__(self, code: str, status: int = 400):
        super().__init__(code)
        self.code, self.status = code, status


def evidence_dir() -> str:
    from apps.core.exports import export_dir  # refuses an EXPORT_ROOT inside MEDIA_ROOT

    path = os.path.join(export_dir(), "student_evidence")
    os.makedirs(path, mode=0o700, exist_ok=True)
    return path


def check_declared_size(meta) -> None:
    """Refuse before the body is read. A missing or bad Content-Length is refused too."""
    raw = meta.get("CONTENT_LENGTH")
    try:
        length = int(raw)
    except (TypeError, ValueError):
        raise EvidenceError("length_required", 411)
    if length > MAX_BYTES + ENVELOPE:
        raise EvidenceError("file_too_large", 413)


def sniff(head: bytes) -> str | None:
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    return None


def save(uploaded) -> str:
    """Validate and store an uploaded file. Returns the evidence_ref (`upload:<name>`)."""
    if uploaded.size > MAX_BYTES:
        raise EvidenceError("file_too_large", 413)
    if uploaded.size == 0:
        raise EvidenceError("empty_file")
    uploaded.seek(0)
    kind = sniff(uploaded.read(8))
    if kind is None:
        raise EvidenceError("unsupported_type", 415)
    uploaded.seek(0)
    name = f"{secrets.token_hex(16)}.{kind}"
    path = os.path.join(evidence_dir(), name)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as fh:
            for chunk in uploaded.chunks():
                fh.write(chunk)
    except Exception:
        _remove(path)
        raise
    return PREFIX + name


def path_for(ref: str) -> str | None:
    """The file behind an evidence_ref, or None when the ref is not an upload or the file is gone."""
    if not ref.startswith(PREFIX):
        return None
    name = ref[len(PREFIX):]
    if not _NAME.match(name):  # also blocks any path trick
        return None
    path = os.path.join(evidence_dir(), name)
    return path if os.path.isfile(path) else None


def content_type(ref: str) -> str:
    return TYPES.get(ref.rsplit(".", 1)[-1], "application/octet-stream")


def _remove(path: str) -> bool:
    try:
        os.remove(path)
        return True
    except FileNotFoundError:
        return False


def purge_old() -> int:
    """Delete evidence files past retention. Returns how many requests were cleared."""
    from django.db.models import Q

    from .models import StudentVerification

    cutoff = timezone.now() - timedelta(days=RETENTION_DAYS)
    due = StudentVerification.objects.filter(evidence_ref__startswith=PREFIX).filter(
        Q(status="rejected", decided_at__lt=cutoff) | Q(status="approved", expires_at__lt=cutoff))
    cleared = 0
    for v in due:
        path = path_for(v.evidence_ref)
        if path:
            _remove(path)
        v.evidence_ref = "deleted"
        v.save(update_fields=["evidence_ref", "updated_at"])
        cleared += 1
    return cleared


@shared_task(name="apps.payments.student_evidence.purge_student_evidence")
def purge_student_evidence() -> int:
    from . import promotions

    if not promotions.enabled():
        return 0
    return purge_old()

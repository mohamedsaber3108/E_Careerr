"""Code-enforced data retention (docs/go-live/RETENTION.md).

Runs daily from Celery beat (`apps.accounts.tasks_gdpr.enforce_data_retention`) behind the switch `data_retention`
(default OFF). The periods are technical defaults, meant to be confirmed by the owner and counsel; each can be
overridden in Django settings (RETENTION_EXPORT_DAYS, RETENTION_APPLY_CLICK_DAYS, RETENTION_EVENT_LOG_DAYS).

Rules
- Rows of a user under an active LegalHold are never touched.
- Work is done in batches, and the counts are returned for the log.
- This engine does not replace apps.legal.retention_service, which enforces RetentionPolicy rows (dry-run by default).
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.core.files.storage import default_storage
from django.utils import timezone

logger = logging.getLogger(__name__)

FLAG = "data_retention"
DEFAULT_EXPORT_DAYS = 90        # export request rows and any leftover file (the file itself goes after 30 days)
DEFAULT_APPLY_CLICK_DAYS = 365
DEFAULT_EVENT_LOG_DAYS = 365
BATCH = 2000


def _days(name: str, default: int) -> int:
    value = getattr(settings, name, default)
    return value if isinstance(value, int) and value > 0 else default


def _held_user_ids() -> set:
    from apps.legal.models import LegalHold

    return set(LegalHold.objects.filter(released_at__isnull=True, user__isnull=False).values_list("user_id", flat=True))


def _delete_in_batches(qs, batch: int = BATCH) -> int:
    total = 0
    while True:
        ids = list(qs.values_list("pk", flat=True)[:batch])
        if not ids:
            return total
        qs.model._default_manager.filter(pk__in=ids).delete()
        total += len(ids)


def purge_exports(now, held) -> int:
    from apps.accounts.models_gdpr import DataExportRequest

    cutoff = now - timedelta(days=_days("RETENTION_EXPORT_DAYS", DEFAULT_EXPORT_DAYS))
    qs = DataExportRequest.objects.filter(requested_at__lt=cutoff).exclude(status__in=["pending", "processing"])
    if held:
        qs = qs.exclude(user_id__in=held)
    n = 0
    for req in qs.iterator():
        if req.file_path:
            try:
                default_storage.delete(req.file_path)
            except Exception:
                logger.warning("retention: could not delete export file %s", req.file_path, exc_info=True)
        req.delete()
        n += 1
    return n


def purge_apply_clicks(now, held) -> int:
    from apps.jobs.models import ApplyClick

    cutoff = now - timedelta(days=_days("RETENTION_APPLY_CLICK_DAYS", DEFAULT_APPLY_CLICK_DAYS))
    qs = ApplyClick.objects.filter(clicked_at__lt=cutoff)
    if held:
        qs = qs.exclude(user_id__in=held)
    return _delete_in_batches(qs)


def purge_event_log(now, held) -> int:
    from apps.events.models import EventLog

    cutoff = now - timedelta(days=_days("RETENTION_EVENT_LOG_DAYS", DEFAULT_EVENT_LOG_DAYS))
    qs = EventLog.objects.filter(created_at__lt=cutoff)
    if held:
        qs = qs.exclude(user_id__in=held)
    return _delete_in_batches(qs)


def enforce(now=None) -> dict:
    """Run every code-enforceable retention rule once. Returns {rule: rows removed}."""
    now = now or timezone.now()
    held = _held_user_ids()
    result: dict[str, int] = {}
    for name, fn in (("data_exports", purge_exports), ("apply_clicks", purge_apply_clicks),
                     ("event_log", purge_event_log)):
        try:
            result[name] = fn(now, held)
        except Exception:
            logger.error("retention: %s failed", name, exc_info=True)
            result[name] = -1
    return result

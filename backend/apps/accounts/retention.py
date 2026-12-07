"""Code-enforced data retention (docs/go-live/RETENTION.md).

Runs daily from Celery beat (`apps.accounts.tasks_gdpr.enforce_data_retention`). Everything except contact messages
is behind the switch `data_retention` (default OFF); contact messages are purged after CONTACT_RETENTION_DAYS
whatever the switch says. The periods are technical defaults, meant to be confirmed by the owner and counsel; each can be
overridden in Django settings (RETENTION_EXPORT_DAYS, RETENTION_APPLY_CLICK_DAYS, RETENTION_EVENT_LOG_DAYS,
CONTACT_RETENTION_DAYS).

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
DEFAULT_CONTACT_DAYS = 365      # contact form messages kept as staff notifications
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


def purge_contact_messages(now, held) -> int:
    """Contact form messages (staff notifications with entity_ref ``contact:<sender hash>``) older than the period.

    A sender whose address belongs to a user under legal hold is skipped. The copy that was e-mailed to the support
    mailbox is outside the platform and is not touched here.
    """
    from apps.core.contact import CONTACT_REF_PREFIX, sender_hash
    from apps.core.models import AdminNotification

    cutoff = now - timedelta(days=_days("CONTACT_RETENTION_DAYS", DEFAULT_CONTACT_DAYS))
    qs = AdminNotification.objects.filter(entity_ref__startswith=CONTACT_REF_PREFIX, first_seen__lt=cutoff)
    if held:
        from django.contrib.auth import get_user_model

        held_hashes = {sender_hash(e) for e in get_user_model().objects.filter(pk__in=held).values_list("email", flat=True)}
        qs = qs.exclude(entity_ref__in=[f"{CONTACT_REF_PREFIX}{h}" for h in held_hashes])
    return _delete_in_batches(qs)


def enforce_contact_only(now=None) -> int:
    """Contact message purge on its own. It runs every day whether or not the `data_retention` switch is on,
    because the messages are public-form input kept only so staff can answer them. -1 when it failed."""
    try:
        return purge_contact_messages(now or timezone.now(), _held_user_ids())
    except Exception:
        logger.error("retention: contact_messages failed", exc_info=True)
        return -1


def enforce(now=None) -> dict:
    """Run every code-enforceable retention rule once. Returns {rule: rows removed}."""
    now = now or timezone.now()
    held = _held_user_ids()
    result: dict[str, int] = {}
    for name, fn in (("data_exports", purge_exports), ("apply_clicks", purge_apply_clicks),
                     ("event_log", purge_event_log), ("contact_messages", purge_contact_messages)):
        try:
            result[name] = fn(now, held)
        except Exception:
            logger.error("retention: %s failed", name, exc_info=True)
            result[name] = -1
    return result

"""
Spec 01 task 6: staff alerts with severity, dedupe and a work flow.

    from apps.core.admin_notifications import raise_notification
    raise_notification(category="scraping", severity="high", title="Source X failed",
                       dedupe_key="source:42:failed", entity_ref="source:42")

Same dedupe_key while not resolved: count goes up and last_seen moves; no new row. A snoozed row wakes
up when the snooze ends (a repeat after that reopens it). Never raises: an alert must not break the
caller. Needs no request.
"""
from __future__ import annotations

import logging

from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from apps.core.models import AdminNotification

logger = logging.getLogger(__name__)
SEVERITIES = ("info", "warning", "high", "critical")
CATEGORIES = [c for c, _ in AdminNotification.CATEGORY_CHOICES]


def raise_notification(*, category: str, severity: str, title: str, dedupe_key: str,
                       body: str = "", entity_ref: str = "") -> AdminNotification | None:
    if category not in CATEGORIES or severity not in SEVERITIES or not dedupe_key:
        logger.error("admin_notification_rejected category=%s severity=%s", category, severity)
        return None
    try:
        now = timezone.now()
        for _attempt in range(2):
            with transaction.atomic():
                row = AdminNotification.objects.select_for_update().exclude(status="resolved").filter(
                    dedupe_key=dedupe_key).first()
                if row is not None:
                    row.count = F("count") + 1
                    row.last_seen = now
                    # a higher severity wins; a snooze that ended reopens the row
                    if SEVERITIES.index(severity) > SEVERITIES.index(row.severity):
                        row.severity = severity
                    if row.status == "snoozed" and row.snoozed_until and row.snoozed_until <= now:
                        row.status = "open"
                        row.snoozed_until = None
                    row.save()
                    row.refresh_from_db()
                    return row
                try:
                    return AdminNotification.objects.create(
                        category=category, severity=severity, title=title[:200], body=body,
                        dedupe_key=dedupe_key[:200], entity_ref=entity_ref[:200], last_seen=now,
                    )
                except IntegrityError:
                    continue  # another worker created it first: loop and count it
    except Exception:
        logger.exception("admin_notification_failed key=%s", dedupe_key)
    return None

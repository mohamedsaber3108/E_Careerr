"""
Spec 01 task 6: staff alerts with severity, dedupe and a work flow.

    from apps.core.admin_notifications import raise_notification
    raise_notification(category="scraping", severity="high", title="Source X failed",
                       dedupe_key="source:42:failed", entity_ref="source:42")

Same dedupe_key while not resolved: count goes up and last_seen moves; no new row. A snoozed row wakes
up when the snooze ends (a repeat after that reopens it). Never raises: an alert must not break the
caller. Needs no request.

M17.2b: a NEW high or critical alert (or an alert that rises to high or critical) is emailed to its assignee and the
on-call list (apps.monitoring.models.OnCallContact). Inside an active maintenance window the alert is recorded but
nobody is emailed. While a known issue (apps.monitoring.models.Issue.known_issue) covers the key, repeats are counted
and not delivered. SMS: the project has no SMS provider, so there is no SMS channel.
"""
from __future__ import annotations

import logging

from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.core.models import AdminNotification

logger = logging.getLogger(__name__)
SEVERITIES = ("info", "warning", "high", "critical")
CATEGORIES = [c for c, _ in AdminNotification.CATEGORY_CHOICES]
DELIVER_SEVERITIES = ("high", "critical")


def raise_notification(*, category: str, severity: str, title: str, dedupe_key: str,
                       body: str = "", entity_ref: str = "") -> AdminNotification | None:
    if category not in CATEGORIES or severity not in SEVERITIES or not dedupe_key:
        logger.error("admin_notification_rejected category=%s severity=%s", category, severity)
        return None
    try:
        now = timezone.now()
        for _attempt in range(2):
            deliver = False
            with transaction.atomic():
                row = AdminNotification.objects.select_for_update().exclude(status="resolved").filter(
                    dedupe_key=dedupe_key).first()
                if row is not None:
                    row.count = F("count") + 1
                    row.last_seen = now
                    # a higher severity wins; a snooze that ended reopens the row
                    if SEVERITIES.index(severity) > SEVERITIES.index(row.severity):
                        row.severity = severity
                        deliver = severity in DELIVER_SEVERITIES
                    if row.status == "snoozed" and row.snoozed_until and row.snoozed_until <= now:
                        row.status = "open"
                        row.snoozed_until = None
                    row.save()
                    row.refresh_from_db()
                else:
                    try:
                        row = AdminNotification.objects.create(
                            category=category, severity=severity, title=title[:200], body=body,
                            dedupe_key=dedupe_key[:200], entity_ref=entity_ref[:200], last_seen=now,
                            status="acknowledged" if _known_issue(dedupe_key) else "open",
                        )
                        deliver = severity in DELIVER_SEVERITIES
                    except IntegrityError:
                        continue  # another worker created it first: loop and count it
            if deliver:
                deliver_notification(row)
            return row
    except Exception:
        logger.exception("admin_notification_failed key=%s", dedupe_key)
    return None


def _known_issue(dedupe_key: str) -> bool:
    """True while a known issue (not expired) covers this alert key (M18.4)."""
    try:
        from apps.monitoring.models import Issue

        return Issue.objects.filter(known_issue=True, alert_key=dedupe_key[:200]).filter(
            Q(known_until__isnull=True) | Q(known_until__gt=timezone.now())).exists()
    except Exception:
        return False


def recipients(row: AdminNotification) -> list[str]:
    """The assignee (when there is one) and every active on-call contact, without repeats."""
    from apps.monitoring.models import OnCallContact

    emails = []
    if row.assignee_id and row.assignee and row.assignee.email:
        emails.append(row.assignee.email)
    emails += list(OnCallContact.objects.filter(is_active=True).values_list("email", flat=True))
    seen, out = set(), []
    for e in emails:
        if e.lower() not in seen:
            seen.add(e.lower())
            out.append(e)
    return out


def _set_delivery(row, status: str, delivered: bool = False) -> None:
    AdminNotification.objects.filter(pk=row.pk).update(
        delivery_status=status, delivered_at=timezone.now() if delivered else None)
    row.delivery_status = status


def deliver_notification(row: AdminNotification) -> str:
    """Email one alert. Returns the delivery status. Never raises."""
    try:
        from apps.monitoring.models import MaintenanceWindow

        if MaintenanceWindow.covering(row.category) is not None:
            _set_delivery(row, "maintenance")
            return "maintenance"
        if _known_issue(row.dedupe_key):
            _set_delivery(row, "known_issue")
            return "known_issue"
        to = recipients(row)
        if not to:
            _set_delivery(row, "no_recipients")
            return "no_recipients"
        from django.conf import settings
        from django.core.mail import send_mail

        send_mail(
            subject=f"[{row.severity.upper()}] {row.title}"[:200],
            message=f"{row.title}\n\nCategory: {row.category}\nSeverity: {row.severity}\n\n{row.body}".strip(),
            from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None), recipient_list=to, fail_silently=False)
        _set_delivery(row, "sent", True)
        return "sent"
    except Exception:
        logger.exception("admin_notification_delivery_failed key=%s", row.dedupe_key)
        try:
            _set_delivery(row, "failed")
        except Exception:
            logger.warning("admin_notifications.deliver_notification: suppressed error", exc_info=True)
        return "failed"


def reopen_notification(row: AdminNotification, note: str = "") -> bool:
    """Reopen a resolved alert. False when another alert with the same key is open now (it would break the dedupe rule)."""
    with transaction.atomic():
        row = AdminNotification.objects.select_for_update().get(pk=row.pk)
        if row.status != "resolved":
            return False
        if AdminNotification.objects.exclude(pk=row.pk).exclude(status="resolved").filter(
                dedupe_key=row.dedupe_key).exists():
            return False
        row.status, row.resolved_at, row.snoozed_until = "open", None, None
        row.reopened_count += 1
        row.last_seen = timezone.now()
        if note:
            row.notes = list(row.notes) + [{"by": "", "at": timezone.now().isoformat(), "text": note[:500]}]
        row.save()
    return True

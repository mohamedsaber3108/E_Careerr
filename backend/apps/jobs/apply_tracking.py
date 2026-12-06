"""Spec 06 task 6: every Apply click of a signed-in user is stored, and two hours later the app asks
"Did you finish applying?" once. The answer creates (or not) the user's application record.

The platform never submits for the user, so this question is the only way to learn the outcome.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from apps.jobs.models import ApplyClick, Job

logger = logging.getLogger(__name__)

FOLLOWUP_SECONDS = 2 * 60 * 60
CHANNELS = {c[0] for c in ApplyClick.CHANNEL_CHOICES}


def record_click(user, job: Job, channel: str = "external") -> ApplyClick | None:
    """Store one click and queue the follow-up. A repeat click on the same job inside two hours reuses the row."""
    if user is None or not getattr(user, "is_authenticated", False):
        return None
    channel = channel if channel in CHANNELS else "external"
    since = timezone.now() - timedelta(seconds=FOLLOWUP_SECONDS)
    recent = ApplyClick.objects.filter(user=user, job=job, clicked_at__gte=since).first()
    if recent is not None:
        return recent
    click = ApplyClick.objects.create(user=user, job=job, channel=channel)
    try:
        from apps.jobs.tasks import send_apply_followup

        send_apply_followup.apply_async(args=[click.pk], countdown=FOLLOWUP_SECONDS)
    except Exception as exc:  # the broker being down must not break Apply
        logger.warning("apply follow-up not queued for click %s: %s", click.pk, type(exc).__name__)
    return click


def _already_applied(click: ApplyClick) -> bool:
    from apps.employers.models import JobApplication

    return JobApplication.objects.filter(user=click.user, job=click.job).exists()


def send_followup(click_id: int) -> bool:
    """Create the in-app question once. Returns True when a notification was created."""
    click = ApplyClick.objects.select_related("job", "user").filter(pk=click_id).first()
    if click is None or click.followup_sent_at or click.outcome or _already_applied(click):
        return False
    from apps.notifications.service import create_and_deliver_notification

    base = str(getattr(settings, "FRONTEND_URL", "")).rstrip("/")
    notification = create_and_deliver_notification(
        user=click.user,
        notification_type="application_update",
        title="Did you finish applying? / هل أكملت التقديم؟",
        message=(
            f"You opened the application for {click.job.title}. Tell us if you sent it, so we can track it for you.\n"
            f"فتحت صفحة التقديم لوظيفة {click.job.title}. أخبرنا إن كنت قد أرسلته لنتابعه معك."
        ),
        related_id=str(click.pk),
        related_type="apply_click",
        related_url=f"{base}/app/jobs/{click.job.slug}?followup={click.pk}",
        priority="low",
    )
    if notification is None:
        return False
    ApplyClick.objects.filter(pk=click.pk).update(followup_sent_at=timezone.now())
    return True


def answer_followup(user, click_id: int, finished: bool) -> dict | None:
    """Save the user's answer. 'Yes' records the application (once) through the existing quick-apply service."""
    click = ApplyClick.objects.select_related("job").filter(pk=click_id, user=user).first()
    if click is None:
        return None
    click.outcome = "finished" if finished else "not_finished"
    click.save(update_fields=["outcome"])
    result = {"outcome": click.outcome, "application_recorded": False}
    if finished:
        from apps.employers.quick_apply_service import quick_apply_service

        rec = quick_apply_service.record_application(user, click.job, method=f"apply_click_{click.channel}")
        result["application_recorded"] = bool(rec["created"])
    return result

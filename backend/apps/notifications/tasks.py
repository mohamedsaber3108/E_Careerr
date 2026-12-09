"""
Celery tasks for notification email delivery and digest batching.
"""

import logging
from html import escape
from datetime import timedelta

from celery import shared_task
from apps.core.task_locks import claim_once, extend_claim, single_instance, unclaim
from django.contrib.auth import get_user_model
from django.utils import timezone

from .models import UserNotification, NotificationPreference, NotificationBatch
from .service import should_send_email, _get_or_create_preferences

logger = logging.getLogger(__name__)
User = get_user_model()

NOTIFICATION_MAIL_TYPE = "notification"
CLAIM_TTL = 10 * 60  # a claim without a confirmed send frees itself after this long
SENT_TTL = 7 * 24 * 3600


@shared_task(ignore_result=True)
def deliver_notification(notification_id: int):
    """
    Send email for a single notification, respecting user preferences.

    Called asynchronously when alert_frequency is 'instant'.
    """
    try:
        notification = UserNotification.objects.select_related('user').get(id=notification_id)
    except UserNotification.DoesNotExist:
        logger.error(f"deliver_notification: notification {notification_id} not found")
        return

    user = notification.user
    prefs = _get_or_create_preferences(user)

    # Double-check preferences (might have changed between creation and delivery)
    if not should_send_email(prefs, notification.notification_type):
        logger.info(
            f"deliver_notification: skipping email for notification {notification_id} "
            f"(user prefs disallow)"
        )
        return

    # A retry or a double queue must not mail the same notification twice: the first run claims it, and the
    # claim is given back only when the send failed, so a later retry can try again.
    # A policy block is not a provider failure: email_off and unsubscribed are final, a rate cap is retried
    # after its window. Neither takes the claim.
    from apps.emails import policy

    reason = policy.blocked_reason(user, user.email, NOTIFICATION_MAIL_TYPE)
    if reason:
        if reason == "rate_cap":
            _retry_after_cap(notification_id)
        else:
            logger.info(f"deliver_notification: {notification_id} not sent ({reason}), final")
        return

    # The claim is short: a worker that dies mid-send frees it after CLAIM_TTL, and it is kept for a week
    # only once the mail really left.
    claim = f"notification-email:{notification_id}"
    if not claim_once(claim, CLAIM_TTL):
        logger.info(f"deliver_notification: {notification_id} already handled, not sending again")
        return

    # Send email via the email service
    from apps.emails.service import email_service

    subject = notification.title
    html_content = _build_notification_html(notification)
    text_content = notification.message

    try:
        success, tracking_id = email_service.send_email(
            to_email=user.email,
            subject=subject,
            html_content=html_content,
            text_content=text_content,
            template_type=NOTIFICATION_MAIL_TYPE,
            user=user,
        )
    except Exception:
        unclaim(claim)
        raise

    if success:
        extend_claim(claim, SENT_TTL)
    else:
        unclaim(claim)
        _retry_later(notification_id)

    # Update batch counters if a batch exists for today
    _update_batch_counters(success)

    if success:
        logger.info(f"Notification email sent for notification {notification_id} to {user.email}")
    else:
        logger.error(f"Failed to send notification email for {notification_id} to {user.email}")


def _retry_after_cap(notification_id: int) -> bool:
    """The hourly mail cap is full: try again once the window has moved on (at most 6 times)."""
    from django.core.cache import cache

    key = f"notification-email-cap-retries:{notification_id}"
    cache.add(key, 0, 24 * 3600)
    try:
        n = cache.incr(key)
    except ValueError:
        n = 1
    if n > 6:
        logger.error(f"deliver_notification: {notification_id} dropped, mail cap stayed full")
        return False
    deliver_notification.apply_async(args=[notification_id], countdown=3600 + 60)
    return True


def _retry_later(notification_id: int) -> bool:
    """After a failed send, try again with a growing delay, at most EMAIL_PROVIDER_MAX_ATTEMPTS in all
    (default 3). The failure itself is already stored in EmailLog by the mail service. Returns True when
    a retry was queued, False when the cap is reached (the notification stays in the app inbox)."""
    from django.conf import settings
    from django.core.cache import cache

    limit = int(getattr(settings, "EMAIL_PROVIDER_MAX_ATTEMPTS", 3))
    key = f"notification-email-attempts:{notification_id}"
    cache.add(key, 0, 24 * 3600)
    try:
        attempts = cache.incr(key)
    except ValueError:
        attempts = 1
    if attempts >= limit:
        logger.error(f"deliver_notification: giving up on {notification_id} after {attempts} attempts")
        return False
    deliver_notification.apply_async(args=[notification_id], countdown=60 * 2 ** attempts)
    return True


@shared_task
@single_instance("notifications.digest", ttl=4 * 3600)  # one mail per user: a large audience can take hours
def send_notification_digest():
    """
    Send batched digest emails for users with daily/weekly frequency.

    Intended to be scheduled:
    - Daily at a configurable time for 'daily' users
    - Weekly (e.g., every Monday) for 'weekly' users
    """
    now = timezone.now()

    # Create a batch record
    batch = NotificationBatch.objects.create(
        batch_type='digest',
        status='processing',
        started_at=now,
    )

    total_sent = 0
    total_failed = 0

    # Process daily digest users
    daily_prefs = NotificationPreference.objects.filter(
        alert_frequency='daily',
        email_enabled=True,
    ).select_related('user')

    for pref in daily_prefs:
        sent = _send_digest_for_user(pref.user, pref, period_hours=24)
        if sent:
            total_sent += 1
        else:
            total_failed += 1

    # Process weekly digest users (only on the configured day or every run)
    # Weekly users get their digest if there are 7+ days of unsent notifications
    weekly_prefs = NotificationPreference.objects.filter(
        alert_frequency='weekly',
        email_enabled=True,
    ).select_related('user')

    for pref in weekly_prefs:
        sent = _send_digest_for_user(pref.user, pref, period_hours=168)
        if sent:
            total_sent += 1
        else:
            total_failed += 1

    # Finalize batch
    batch.total_notifications = total_sent + total_failed
    batch.sent_count = total_sent
    batch.failed_count = total_failed
    batch.status = 'completed'
    batch.completed_at = timezone.now()
    batch.save()

    logger.info(f"Notification digest complete: {total_sent} sent, {total_failed} failed")
    return {'sent': total_sent, 'failed': total_failed}


def _send_digest_for_user(user, prefs: NotificationPreference, period_hours: int) -> bool:
    """
    Gather unread notifications for the period and send a digest email.

    Returns True if email sent successfully, False otherwise.
    """
    cutoff = timezone.now() - timedelta(hours=period_hours)

    notifications = UserNotification.objects.filter(
        user=user,
        sent_at__gte=cutoff,
        status='unread',
    ).order_by('-sent_at')

    if not notifications.exists():
        return False  # Nothing to send

    # One digest per user per day (or week): a re-run of the task after a crash does not mail it again.
    bucket = timezone.now().strftime("%G-%V" if period_hours >= 168 else "%Y%m%d")
    from apps.emails import policy

    reason = policy.blocked_reason(user, user.email, "notification_digest")
    if reason:
        # A policy block is final for this period (the next run picks the user up again); no claim is taken.
        logger.info(f"digest for user {user.pk} not sent ({reason})")
        return False

    claim = f"notification-digest:{user.pk}:{period_hours}:{bucket}"
    if not claim_once(claim, CLAIM_TTL):
        return False

    try:
        # Build digest content
        subject = f"Your notification digest ({notifications.count()} updates)"
        html_content = _build_digest_html(user, notifications)
        text_content = _build_digest_text(notifications)

        from apps.emails.service import email_service

        success, _ = email_service.send_email(
            to_email=user.email,
            subject=subject,
            html_content=html_content,
            text_content=text_content,
            template_type="notification_digest",
            user=user,
        )
    except Exception:
        # One user's error must not stop the others, and must not keep that user's digest claimed.
        logger.exception(f"digest for user {user.pk} failed")
        unclaim(claim)
        return False

    if success:
        extend_claim(claim, 8 * 24 * 3600)
    else:
        unclaim(claim)
    return success


def _safe_link(url: str) -> str:
    """An http(s) address, or a site path made absolute; anything else (javascript:, data:) becomes ''."""
    from urllib.parse import urlparse

    from apps.emails.service import site_links

    url = (url or "").strip()
    parsed = urlparse(url)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return url
    if not parsed.scheme and not parsed.netloc and url.startswith("/"):
        return site_links()["site_url"] + url
    return ""


def _build_notification_html(notification: UserNotification) -> str:
    """Build HTML email content for a single notification (brand header, EN or AR). Every user value is escaped."""
    from apps.core import email_brand as brand
    from apps.emails.service import site_links

    lang = brand.user_lang(getattr(notification, "user", None))
    link = _safe_link(notification.related_url)
    button = brand.button(link, brand.TEXT[lang]["view"]) if link else ""
    manage = "إدارة التفضيلات" if lang == "ar" else "Manage preferences"
    why = ("وصلتك هذه الرسالة لأنك فعّلت الإشعارات الفورية." if lang == "ar"
           else "You received this because you have instant notifications enabled.")
    body = (
        f'<h2 style="color:{brand.TEAL};margin:0 0 12px;">{escape(notification.title)}</h2>'
        f'<p style="color:#444;font-size:16px;line-height:1.5;">{escape(notification.message)}</p>{button}'
    )
    footer = (f'{escape(why)} <a href="{escape(site_links()["unsubscribe_url"], quote=True)}" '
              f'style="color:{brand.TEAL};">{escape(manage)}</a>')
    return brand.wrap(body, lang, footer, title=notification.title)


def _build_digest_html(user, notifications) -> str:
    """Build HTML email content for a digest of notifications (brand header, EN or AR). Every user value is escaped."""
    from apps.core import email_brand as brand
    from apps.emails.service import site_links

    lang = brand.user_lang(user)
    items_html = ""
    for n in notifications[:20]:  # Cap at 20 items
        items_html += (
            f'<tr><td style="padding:10px;border-bottom:1px solid #eee;">'
            f'<strong style="color:{brand.TEAL};">{escape(n.title)}</strong><br>'
            f'<span style="color:#666;font-size:14px;">{escape(n.message[:100])}</span></td></tr>'
        )
    count = notifications.count()
    heading = "ملخص إشعاراتك" if lang == "ar" else "Your Notification Digest"
    intro = f"لديك {count} إشعارات جديدة:" if lang == "ar" else f"You have {count} new notifications:"
    manage = "إدارة تفضيلات الإشعارات" if lang == "ar" else "Manage notification preferences"
    body = (
        f'<h2 style="color:{brand.TEAL};margin:0 0 12px;">{escape(heading)}</h2>'
        f'<p style="color:#444;">{escape(intro)}</p>'
        f'<table style="width:100%;border-collapse:collapse;">{items_html}</table>'
    )
    footer = (f'<a href="{escape(site_links()["unsubscribe_url"], quote=True)}" '
              f'style="color:{brand.TEAL};">{escape(manage)}</a>')
    return brand.wrap(body, lang, footer, title=heading)


def _build_digest_text(notifications) -> str:
    """Build plain text content for a digest email."""
    lines = [f"You have {notifications.count()} new notifications:\n"]
    for n in notifications[:20]:
        lines.append(f"- {n.title}: {n.message[:80]}")
    from apps.emails.service import site_links

    lines.append(f"\nManage preferences: {site_links()['unsubscribe_url']}")
    return "\n".join(lines)


def _update_batch_counters(success: bool):
    """Update the most recent active batch's counters."""
    try:
        batch = NotificationBatch.objects.filter(
            batch_type='alert',
            status='processing',
        ).order_by('-started_at').first()

        if not batch:
            # Create or get today's alert batch
            batch, created = NotificationBatch.objects.get_or_create(
                batch_type='alert',
                status='processing',
                defaults={'started_at': timezone.now()},
            )

        if success:
            batch.sent_count += 1
        else:
            batch.failed_count += 1
        batch.total_notifications += 1
        batch.save()
    except Exception as exc:
        logger.warning(f"Failed to update batch counters: {exc}")


@shared_task(bind=True, max_retries=24, name='apps.notifications.tasks.run_campaign_send')  # every 10 min for 4 h (lock TTL)
@single_instance("notifications.campaign_send", ttl=4 * 3600, key=lambda self, send_id, *a, **k: send_id, retry_in=600)
def run_campaign_send(self, send_id: int) -> dict:
    """Send the pending deliveries of one campaign (spec 08 task 5). No-op while `campaigns` is off."""
    from . import campaigns

    return campaigns.run_send(send_id)


@shared_task(name='apps.notifications.tasks.resume_campaign_sends')
@single_instance("notifications.campaign_resume", ttl=1800)
def resume_campaign_sends() -> int:
    """Hourly: continue running campaigns whose deliveries waited for quiet hours or mail room."""
    from . import campaigns
    from .models import CampaignSend

    if not campaigns.enabled():
        return 0
    ids = list(CampaignSend.objects.filter(status="running").values_list("pk", flat=True))
    for pk in ids:
        run_campaign_send.delay(pk)
    return len(ids)

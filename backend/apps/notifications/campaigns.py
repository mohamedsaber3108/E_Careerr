"""Campaigns (spec 08 task 5). Behind the `campaigns` switch, OFF by default.

Staff write a template in English and Arabic, send a test to themselves, then send it to a saved
segment. Sending goes through the existing mail path (apps.emails EmailService).

Rules
- marketing: only users `apps.legal.services.can_send_marketing(user, "email")` allows (consent is
  checked again at the moment of sending); every mail carries a one-click unsubscribe link; at most
  CAMPAIGN_MAX_MARKETING_PER_USER marketing mails per user in CAMPAIGN_CAP_DAYS days (default 2 in 7);
  nothing is sent during quiet hours: the user's own quiet hours when set, and a platform window
  CAMPAIGN_QUIET_START to CAMPAIGN_QUIET_END (default 21:00 to 08:00, in TIME_ZONE). A delivery that
  meets quiet hours stays pending and the hourly task tries it again.
- transactional: service messages. No marketing consent needed, no cap, no quiet hours, and a link to
  the notification settings instead of an unsubscribe link. The user's "email off" choice is respected.
- The sender must type the audience size shown in the preview (a human confirmation).
- Nothing here writes or reads payment data; nothing is AI generated.
"""
from __future__ import annotations

import html
import logging
from datetime import datetime, time, timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from .models import CampaignDelivery, CampaignSend, CampaignTemplate, NotificationPreference

logger = logging.getLogger(__name__)
FLAG = "campaigns"
MAX_AUDIENCE = 5000


class CampaignError(ValueError):
    def __init__(self, code, field=""):
        super().__init__(code)
        self.code, self.field = code, field


def enabled() -> bool:
    from apps.core.flags import is_enabled

    return is_enabled(FLAG, default=False)


# ── templates ─────────────────────────────────────────────────────────────

def clean_template(body: dict) -> dict:
    out = {}
    for key, limit in (("name", 120), ("subject_en", 200), ("subject_ar", 200), ("body_en", 8000), ("body_ar", 8000)):
        value = str(body.get(key) or "").strip()
        if not value:
            raise CampaignError("required", key)
        out[key] = value[:limit]
    kind = body.get("kind", "marketing")
    if kind not in ("marketing", "transactional"):
        raise CampaignError("bad_kind", "kind")
    out["kind"] = kind
    return out


# ── rendering ─────────────────────────────────────────────────────────────

def _paragraphs(text):
    return "".join(f"<p>{html.escape(p)}</p>" for p in text.split("\n\n") if p.strip()) or f"<p>{html.escape(text)}</p>"


def render_email(template, user, *, test=False) -> tuple[str, str, str]:
    """(subject, html, text), English and Arabic in one message."""
    from apps.emails.service import email_service, site_links

    links = site_links()
    site = html.escape(links["site_url"])
    if template.kind == "marketing":
        from apps.emails.views import unsubscribe_token

        one_click = f"{email_service.tracking_domain.rstrip('/')}/emails/unsubscribe/{unsubscribe_token(user)}/"
        foot = (f"<p style='font-size:12px;color:#666'>You get this because you agreed to receive updates. "
                f"<a href='{html.escape(one_click)}'>Unsubscribe</a> · "
                f"<a href='{html.escape(links['unsubscribe_url'])}'>Notification settings</a><br>"
                f"<span dir='rtl'>وصلتك هذه الرسالة لأنك وافقت على استلام التحديثات. "
                f"<a href='{html.escape(one_click)}'>إلغاء الاشتراك</a></span></p>")
        text_foot = f"Unsubscribe / إلغاء الاشتراك: {one_click}\n"
    else:
        foot = (f"<p style='font-size:12px;color:#666'>This is a service message about your account. "
                f"<a href='{html.escape(links['unsubscribe_url'])}'>Notification settings</a></p>")
        text_foot = f"Notification settings: {links['unsubscribe_url']}\n"
    page = (f"<div style='font-family:sans-serif;max-width:560px'>"
            f"<div dir='ltr' lang='en'>{_paragraphs(template.body_en)}<p><a href='{site}'>USAM Career</a></p></div><hr>"
            f"<div dir='rtl' lang='ar'>{_paragraphs(template.body_ar)}<p><a href='{site}'>USAM Career</a></p></div><hr>"
            f"{foot}</div>")
    text = (f"{template.body_en}\n\n{links['site_url']}\n\n---\n{template.body_ar}\n\n{links['site_url']}\n\n"
            f"{text_foot}")
    subject = f"{template.subject_en} | {template.subject_ar}"
    return ("[TEST] " + subject if test else subject), page, text


def test_send(template, staff_user) -> bool:
    """One mail to the staff member's own address. Writes no delivery row and uses no audience."""
    from apps.emails.service import email_service

    if not staff_user.email:
        raise CampaignError("no_email")
    subject, page, text = render_email(template, staff_user, test=True)
    ok, _ = email_service.send_email(staff_user.email, subject, page, text_content=text,
                                     template_type="campaign_test", user=staff_user)
    return bool(ok)


# ── quiet hours ───────────────────────────────────────────────────────────

def _parse(value, default):
    try:
        h, m = str(value or default).split(":")
        return time(int(h), int(m))
    except (ValueError, TypeError):
        h, m = default.split(":")
        return time(int(h), int(m))


def _in_window(now_t: time, start: time, end: time) -> bool:
    if start == end:
        return False
    return start <= now_t < end if start < end else (now_t >= start or now_t < end)


def in_quiet_hours(user, now=None) -> bool:
    now = timezone.localtime(now or timezone.now())
    t = now.time()
    if _in_window(t, _parse(getattr(settings, "CAMPAIGN_QUIET_START", ""), "21:00"),
                  _parse(getattr(settings, "CAMPAIGN_QUIET_END", ""), "08:00")):
        return True
    prefs = NotificationPreference.objects.filter(user=user).first()
    if prefs and prefs.quiet_hours_enabled and prefs.quiet_hours_start and prefs.quiet_hours_end:
        return _in_window(t, prefs.quiet_hours_start, prefs.quiet_hours_end)
    return False


def _cap():
    return (int(getattr(settings, "CAMPAIGN_MAX_MARKETING_PER_USER", 2)),
            int(getattr(settings, "CAMPAIGN_CAP_DAYS", 7)))


def _marketing_sent(user_id, now) -> int:
    _n, days = _cap()
    return CampaignDelivery.objects.filter(
        user_id=user_id, status__in=("sent",), send__kind="marketing", sent_at__gte=now - timedelta(days=days),
    ).count()


# ── audience and sending ─────────────────────────────────────────────────

def audience(segment, kind, now=None) -> list:
    """User ids in the segment who are allowed this kind of mail (consent not yet re-checked at send)."""
    from apps.analytics import segments
    from apps.legal.services import can_send_marketing

    User = get_user_model()
    qs = segments.queryset(segment.definition, now).filter(is_active=True, is_deleted=False).exclude(email="")
    ids = []
    for user in qs.order_by("pk")[:MAX_AUDIENCE]:
        if kind == "marketing" and not can_send_marketing(user, "email"):
            continue
        ids.append(user.pk)
    return ids


def start_send(template, segment, staff_user, confirm_count) -> CampaignSend:
    if not enabled():
        raise CampaignError("switched_off")
    ids = audience(segment, template.kind)
    if not ids:
        raise CampaignError("empty_audience")
    if confirm_count != len(ids):
        raise CampaignError("count_mismatch")
    with transaction.atomic():
        send = CampaignSend.objects.create(template=template, segment_id=segment.pk, kind=template.kind,
                                           audience_size=len(ids), created_by=staff_user)
        CampaignDelivery.objects.bulk_create([CampaignDelivery(send=send, user_id=i) for i in ids])
    return send


def deliver_one(delivery_id: int, now=None) -> str:
    """Send to one user, defer it, or record why not. Returns sent|failed|skipped|pending. Safe to call twice."""
    from apps.emails.service import email_service
    from apps.legal.services import can_send_marketing

    now = now or timezone.now()
    User = get_user_model()
    with transaction.atomic():
        d = CampaignDelivery.objects.select_for_update().select_related("send__template").get(pk=delivery_id)
        if d.status != "pending":
            return d.status
        user = User.objects.select_for_update().get(pk=d.user_id)
        template, kind = d.send.template, d.send.kind
        reason = ""
        if not user.is_active or getattr(user, "is_deleted", False) or not user.email:
            reason = "inactive_account"
        elif kind == "marketing":
            if not can_send_marketing(user, "email"):
                reason = "opted_out"
            elif _marketing_sent(user.pk, now) >= _cap()[0]:
                reason = "cap"
            elif in_quiet_hours(user, now):
                return "pending"  # try again later
        else:
            prefs = NotificationPreference.objects.filter(user=user).first()
            if prefs and not prefs.email_enabled:
                reason = "email_off"
        if not reason:
            # The mail policy runs again inside send_email; asking it first tells a final block (unsubscribed,
            # email off) from a full hourly cap, which only waits for the next run like quiet hours.
            from apps.emails import policy

            blocked = policy.blocked_reason(user, user.email,
                                            "campaign" if kind == "marketing" else "campaign_transactional")
            if blocked == "rate_cap":
                return "pending"
            reason = blocked or ""
        if reason:
            d.status, d.reason = "skipped", reason
            d.save(update_fields=["status", "reason"])
            return "skipped"
        d.status, d.sent_at = "sent", now  # counts against the cap from this moment
        d.save(update_fields=["status", "sent_at"])
    subject, page, text = render_email(template, user)
    ok, _ = email_service.send_email(user.email, subject, page, text_content=text,
                                     template_type="campaign" if kind == "marketing" else "campaign_transactional", user=user)
    if not ok:
        d.status, d.reason, d.sent_at = "failed", "send_failed", None
        d.save(update_fields=["status", "reason", "sent_at"])
    return d.status


def run_send(send_id: int, now=None) -> dict:
    """Work through the pending deliveries. Quiet-hour deliveries stay pending for the next run."""
    from apps.emails.service import email_service

    if not enabled():
        return {"sent": 0, "stopped": "switched_off"}
    send = CampaignSend.objects.filter(pk=send_id, status="running").first()
    if send is None:
        return {"sent": 0, "stopped": "not_running"}
    sent, stopped = 0, ""
    for did in list(send.deliveries.filter(status="pending").values_list("pk", flat=True)):
        if email_service.get_available_account() is None:
            stopped = "no_mail_account_room"
            break
        if deliver_one(did, now) == "sent":
            sent += 1
    if not send.deliveries.filter(status="pending").exists():
        send.status = "done"
        send.save(update_fields=["status"])
    return {"sent": sent, "stopped": stopped}


def stop_send(send: CampaignSend):
    send.status = "stopped"
    send.save(update_fields=["status"])
    send.deliveries.filter(status="pending").update(status="skipped", reason="stopped")


def counts(send: CampaignSend) -> dict:
    from django.db.models import Count

    out = {s: 0 for s, _ in CampaignDelivery.STATUSES}
    for r in send.deliveries.values("status").annotate(n=Count("id")):
        out[r["status"]] = r["n"]
    return out

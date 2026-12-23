"""Rules every outgoing e-mail passes before it leaves `EmailService.send_email` (AUDIT 12.9).

1. Mandatory mail (password reset, verification, security, receipts, legal notices) skips every check below.
2. All other mail honours the user's notification settings: `email_enabled` off blocks it.
3. Optional mail (alerts, digests, win-back, campaigns, re-engagement) is also blocked after a one-click
   unsubscribe (`MarketingPreference.unsubscribed_at`); marketing kinds additionally need marketing consent.
4. Per-user send cap (cost): at most EMAIL_MAX_PER_USER_PER_HOUR (default 5) and EMAIL_MAX_PER_USER_PER_DAY
   (default 15) optional mails (OPTIONAL_TYPES, by EmailLog.mail_type) that left successfully; 0 turns a cap off.
5. Subjects: line breaks removed (no header injection), e-mail addresses and long digit runs masked (no PII),
   200 characters at most (the log column).
"""
from __future__ import annotations

import re
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

MANDATORY_TYPES = frozenset({
    "password_reset", "email_verification", "security", "receipt", "invoice", "legal", "account_deletion",
})
MARKETING_TYPES = frozenset({"winback", "campaign", "re_engagement", "weekly_career_digest", "monthly_career_report"})
OPTIONAL_TYPES = MARKETING_TYPES | {"job_alert", "weekly_digest", "notification_digest", "notification"}
# Service notices sent through the campaign tool (account or policy changes). Decision: they honour the
# "email off" setting but not the marketing unsubscribe, because they are not marketing and not optional.
SERVICE_TYPES = frozenset({"campaign_transactional"})
EXEMPT_FROM_CAP = frozenset({"campaign_test"})

_EMAIL = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
_DIGITS = re.compile(r"(?:\+?\d[\s().-]?){8,}")


def clean_subject(subject, to_email: str = "") -> str:
    text = " ".join(str(subject or "").split())
    if to_email:
        text = text.replace(to_email, "[email]")
    text = _EMAIL.sub("[email]", text)
    text = _DIGITS.sub("[number]", text)
    return text[:200]


def _cap(name: str, default: int) -> int:
    return int(getattr(settings, name, default))


def over_cap(user, to_email: str) -> bool:
    from .models import EmailLog

    # Only optional mail uses up the cap: welcome, employer and other non-optional mail never blocks an alert.
    qs = EmailLog.objects.filter(failed=False, mail_type__in=OPTIONAL_TYPES)
    qs = qs.filter(user=user) if user is not None and getattr(user, "pk", None) else qs.filter(recipient=to_email)
    now = timezone.now()
    for name, default, window in (("EMAIL_MAX_PER_USER_PER_HOUR", 5, timedelta(hours=1)),
                                  ("EMAIL_MAX_PER_USER_PER_DAY", 15, timedelta(days=1))):
        limit = _cap(name, default)
        if limit and qs.filter(sent_at__gte=now - window).count() >= limit:
            return True
    return False


def blocked_reason(user, to_email: str, template_type) -> str | None:
    """Why this mail must not be sent, or None. Mandatory mail is never blocked."""
    kind = template_type or ""
    if kind in MANDATORY_TYPES:
        return None
    if kind in OPTIONAL_TYPES and to_email:
        # Unsubscribed, bounced or complained addresses (outreach suppression list) get no optional mail at all.
        from apps.outreach.models import OutreachSuppression

        if OutreachSuppression.objects.filter(email__iexact=to_email).exists():
            return "suppressed"
    if user is not None and getattr(user, "pk", None):
        from apps.notifications.models import NotificationPreference

        prefs = NotificationPreference.objects.filter(user=user).first()
        if prefs is not None and (not prefs.email_enabled or prefs.alert_frequency == "never"):
            return "email_off"
        if kind in OPTIONAL_TYPES and kind not in SERVICE_TYPES:
            from apps.legal.models import MarketingPreference
            from apps.legal.services import can_send_marketing

            pref = MarketingPreference.objects.filter(user=user).first()
            if pref is not None and pref.unsubscribed_at is not None:
                return "unsubscribed"
            if kind in MARKETING_TYPES and not can_send_marketing(user, "email"):
                return "no_marketing_consent"
    if kind not in EXEMPT_FROM_CAP and over_cap(user, to_email):
        return "rate_cap"
    return None

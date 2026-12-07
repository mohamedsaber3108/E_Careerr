"""AUDIT 12.9: every sender passes the mail policy (preferences, unsubscribe, cap, subject hygiene)."""
from datetime import timedelta
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone

from apps.emails import policy
from apps.emails.models import EmailAccount, EmailLog, EmailTemplate
from apps.emails.service import email_service
from apps.legal.models import MarketingPreference
from apps.notifications import tasks as ntasks
from apps.notifications.models import NotificationPreference, UserNotification

User = get_user_model()
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clean():
    cache.clear()


def _user(email="p@example.test", optin=False):
    u = User.objects.create_user(email=email, password=None)
    if optin:
        MarketingPreference.objects.create(user=u, email_marketing_opt_in=True)
    return u


def _log(user, n=1, minutes_ago=1, failed=False, mail_type="job_alert"):
    for _ in range(n):
        log = EmailLog.objects.create(user=user, recipient=user.email, subject="s", failed=failed, mail_type=mail_type)
        EmailLog.objects.filter(pk=log.pk).update(sent_at=timezone.now() - timedelta(minutes=minutes_ago))


# ── preferences and unsubscribe ─────────────────────────────────────────

def test_mandatory_mail_ignores_every_setting_and_the_cap():
    u = _user()
    NotificationPreference.objects.create(user=u, email_enabled=False, alert_frequency="never")
    MarketingPreference.objects.create(user=u, unsubscribed_at=timezone.now())
    _log(u, 30)
    for kind in policy.MANDATORY_TYPES:
        assert policy.blocked_reason(u, u.email, kind) is None


def test_email_off_blocks_all_non_mandatory_mail():
    u = _user()
    NotificationPreference.objects.create(user=u, email_enabled=False)
    for kind in ("job_alert", "employer_url_dead", "welcome", None, "campaign_transactional"):
        assert policy.blocked_reason(u, u.email, kind) == "email_off"
    p = NotificationPreference.objects.get(user=u)
    p.email_enabled, p.alert_frequency = True, "never"
    p.save()
    assert policy.blocked_reason(u, u.email, "job_alert") == "email_off"


def test_one_click_unsubscribe_stops_every_optional_sender_but_not_service_mail():
    u = _user()
    MarketingPreference.objects.create(user=u, email_marketing_opt_in=True, unsubscribed_at=timezone.now())
    for kind in ("job_alert", "weekly_digest", "weekly_career_digest", "re_engagement", "winback", "campaign",
                 "notification_digest"):
        assert policy.blocked_reason(u, u.email, kind) == "unsubscribed", kind
    for kind in ("employer_application", "campaign_transactional", "welcome", None):
        assert policy.blocked_reason(u, u.email, kind) is None, kind


def test_marketing_kinds_need_consent_even_if_the_caller_forgot_to_check():
    u = _user()  # no marketing preference row
    for kind in ("winback", "campaign", "re_engagement", "weekly_career_digest"):
        assert policy.blocked_reason(u, u.email, kind) == "no_marketing_consent"
    assert policy.blocked_reason(u, u.email, "job_alert") is None  # opted in through profile alerts
    assert policy.blocked_reason(_user("c@example.test", optin=True), "c@example.test", "campaign") is None


# ── per-user cap ────────────────────────────────────────────────────────

def test_hourly_and_daily_caps_count_only_mail_that_left():
    u = _user()
    _log(u, 4)
    assert policy.blocked_reason(u, u.email, "job_alert") is None
    _log(u, 1, failed=True)
    assert policy.blocked_reason(u, u.email, "job_alert") is None  # failures do not count
    _log(u, 1)
    assert policy.blocked_reason(u, u.email, "job_alert") == "rate_cap"
    assert policy.blocked_reason(u, u.email, "password_reset") is None
    v = _user("d@example.test")
    _log(v, 15, minutes_ago=300)  # spread over the day: hourly fine, daily full
    assert policy.blocked_reason(v, v.email, "welcome") == "rate_cap"


def test_caps_count_only_optional_mail():
    u = _user()
    _log(u, 20, mail_type="welcome")
    _log(u, 20, mail_type="employer_url_dead")
    _log(u, 20, mail_type="")  # rows from before the field existed
    assert policy.blocked_reason(u, u.email, "job_alert") is None
    _log(u, 5, mail_type="weekly_digest")
    assert policy.blocked_reason(u, u.email, "job_alert") == "rate_cap"


def test_send_email_records_the_mail_type():
    EmailAccount.objects.create(name="a", email="a@example.test", username_enc="x", password_enc="y", daily_limit=100)
    u = _user()
    with mock.patch("apps.emails.service.smtplib.SMTP"):
        email_service.send_email(u.email, "Hello", "<p>x</p>", user=u, template_type="welcome")
        email_service.send_email(u.email, "Hello", "<p>x</p>", user=u)
    assert sorted(EmailLog.objects.values_list("mail_type", flat=True)) == ["", "welcome"]


@override_settings(EMAIL_MAX_PER_USER_PER_HOUR=0, EMAIL_MAX_PER_USER_PER_DAY=0)
def test_caps_can_be_turned_off():
    u = _user()
    _log(u, 40)
    assert policy.blocked_reason(u, u.email, "job_alert") is None


@override_settings(EMAIL_MAX_PER_USER_PER_HOUR=2)
def test_send_email_stops_at_the_cap_and_never_calls_the_provider_when_blocked():
    EmailAccount.objects.create(name="a", email="a@example.test", username_enc="x", password_enc="y", daily_limit=100)
    u = _user()
    with mock.patch("apps.emails.service.smtplib.SMTP") as smtp:
        results = [email_service.send_email(u.email, "Hello", "<p>x</p>", user=u, template_type="job_alert")[0]
                   for _ in range(4)]
    assert results == [True, True, False, False]
    assert smtp.call_count == 2


def test_send_email_refuses_an_unsubscribed_user_without_touching_smtp():
    EmailAccount.objects.create(name="a", email="a@example.test", username_enc="x", password_enc="y", daily_limit=100)
    u = _user()
    MarketingPreference.objects.create(user=u, unsubscribed_at=timezone.now())
    with mock.patch("apps.emails.service.smtplib.SMTP") as smtp:
        assert email_service.send_email(u.email, "Hi", "<p>x</p>", user=u, template_type="job_alert") == (False, None)
    smtp.assert_not_called()


# ── subjects ────────────────────────────────────────────────────────────

def test_subject_has_no_line_breaks_email_or_phone_and_fits_the_log():
    s = policy.clean_subject("Hi\r\nBcc: evil@x.test\nsara@example.test +20 100 123 4567 ok", "sara@example.test")
    assert "\n" not in s and "\r" not in s
    assert "sara@example.test" not in s and "evil@x.test" not in s and "4567" not in s
    assert "[email]" in s and "[number]" in s
    assert len(policy.clean_subject("x" * 500)) == 200
    assert policy.clean_subject("Job #12345 update") == "Job #12345 update"  # short numbers stay


def test_sent_subject_is_the_cleaned_one():
    EmailAccount.objects.create(name="a", email="a@example.test", username_enc="x", password_enc="y", daily_limit=100)
    u = _user()
    with mock.patch("apps.emails.service.smtplib.SMTP") as smtp:
        email_service.send_email(u.email, f"Hello {u.email}\nBcc: z@x.test", "<p>x</p>", user=u, template_type="welcome")
    sent = smtp.return_value.__enter__.return_value.send_message.call_args[0][0]
    assert "\n" not in sent["Subject"] and u.email not in sent["Subject"]
    assert EmailLog.objects.get().subject == sent["Subject"]


# ── escaping ────────────────────────────────────────────────────────────

def test_notification_email_escapes_user_text_and_drops_unsafe_links():
    u = _user()
    n = UserNotification.objects.create(
        user=u, notification_type="system", title="<script>alert(1)</script>", message='"><img src=x onerror=1>',
        related_url="javascript:alert(1)")
    html = ntasks._build_notification_html(n)
    assert "<script>" not in html and "<img" not in html and "javascript:" not in html
    assert "&lt;script&gt;" in html
    n.related_url = "https://example.test/a?b=1&c=2"
    assert 'href="https://example.test/a?b=1&amp;c=2"' in ntasks._build_notification_html(n)
    n.related_url = "/app/jobs/x"
    assert "/app/jobs/x" in ntasks._build_notification_html(n) and 'href="/app' not in ntasks._build_notification_html(n)
    digest = ntasks._build_digest_html(u, UserNotification.objects.filter(pk=n.pk))
    n.title = "<b>x</b>"
    n.save()
    assert "<b>x</b>" not in ntasks._build_digest_html(u, UserNotification.objects.filter(pk=n.pk))
    assert "http" in digest and "/settings/notifications/" not in digest


def test_template_variables_are_escaped_and_never_evaluated_as_template_code():
    EmailTemplate.objects.create(name="ja", template_type="job_alert", subject="Alert {{ total_jobs }}",
                                 html_body="<p>{{ who }}</p>", text_body="{{ who }}")
    u = _user()
    evil = "<img src=x onerror=1> {{ user.password }} {% load x %}"
    with mock.patch.object(email_service, "send_email", return_value=(True, "t")) as send:
        email_service.send_template_email(u, "job_alert", {"who": evil, "total_jobs": 1})
    html = send.call_args.kwargs["html_content"]
    assert "<img" not in html and "&lt;img" in html
    assert "{{ user.password }}" in html or "{{ user.password }}".replace("{", "&#x7B;") in html or "user.password" in html
    assert u.password not in html if u.password else True


# ── provider failure ────────────────────────────────────────────────────

def test_a_failing_provider_is_retried_with_a_cap_and_then_given_up():
    u = _user()
    n = UserNotification.objects.create(user=u, notification_type="system", title="t", message="m")
    with mock.patch("apps.emails.service.email_service.send_email", return_value=(False, None)) as send, \
            mock.patch.object(ntasks.deliver_notification, "apply_async") as later:
        for _ in range(5):
            ntasks.deliver_notification(n.pk)
    assert send.call_count == 5  # each call tried once; the cap limits queued retries
    assert later.call_count == 2  # attempts 1 and 2 queue a retry, the 3rd gives up
    delays = [c.kwargs["countdown"] for c in later.call_args_list]
    assert delays == [120, 240]


def test_a_successful_retry_stops_the_chain():
    u = _user()
    n = UserNotification.objects.create(user=u, notification_type="system", title="t", message="m")
    with mock.patch("apps.emails.service.email_service.send_email", side_effect=[(False, None), (True, "i")]), \
            mock.patch.object(ntasks.deliver_notification, "apply_async") as later:
        ntasks.deliver_notification(n.pk)
        ntasks.deliver_notification(n.pk)
        ntasks.deliver_notification(n.pk)
    assert later.call_count == 1

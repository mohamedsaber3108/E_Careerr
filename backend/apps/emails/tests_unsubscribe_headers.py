"""Every optional mail carries a signed one-click unsubscribe link and List-Unsubscribe headers (P10 review 14)."""
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client
from django.utils import timezone

from apps.emails import policy
from apps.emails.models import EmailAccount
from apps.emails.service import email_service
from apps.legal.models import MarketingPreference

User = get_user_model()
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _account():
    cache.clear()
    EmailAccount.objects.create(name="a", email="a@example.test", username_enc="x", password_enc="y", daily_limit=100)


def _send(kind, user, html="<html><body><p>x</p></body></html>", text="x"):
    with mock.patch("apps.emails.service.smtplib.SMTP") as smtp:
        ok, _ = email_service.send_email(user.email, "Hi", html, text_content=text, template_type=kind, user=user)
    assert ok
    return smtp.return_value.__enter__.return_value.send_message.call_args[0][0]


@pytest.mark.parametrize("kind", sorted(policy.OPTIONAL_TYPES))
def test_every_optional_mail_type_has_headers_body_link_and_a_working_token(kind):
    u = User.objects.create_user(email=f"{kind}@example.test", password=None)
    MarketingPreference.objects.create(user=u, email_marketing_opt_in=True)
    msg = _send(kind, u)
    url = msg["List-Unsubscribe"].strip("<>")
    assert msg["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    assert "/emails/unsubscribe/" in url
    body = "".join(p.get_payload(decode=True).decode() for p in msg.get_payload())
    assert url in body  # visible link in both the text and html parts
    assert all(url in p.get_payload(decode=True).decode() for p in msg.get_payload())
    path = url[url.index("/emails/unsubscribe/"):]
    assert Client().post(path).status_code == 200  # one-click POST from the mail client
    pref = MarketingPreference.objects.get(user=u)
    assert pref.unsubscribed_at is not None and pref.email_marketing_opt_in is False


def test_mandatory_and_service_mail_has_no_unsubscribe_header():
    u = User.objects.create_user(email="m@example.test", password=None)
    for kind in ("password_reset", "receipt", "campaign_transactional", "welcome"):
        assert _send(kind, u)["List-Unsubscribe"] is None


def test_a_body_that_already_has_the_signed_link_is_not_given_a_second_one():
    u = User.objects.create_user(email="own@example.test", password=None)
    url = email_service.unsubscribe_url(u)
    msg = _send("job_alert", u, html=f"<p><a href='{url}'>Unsubscribe</a></p>", text=f"Unsubscribe {url}")
    assert "".join(p.get_payload(decode=True).decode() for p in msg.get_payload()).count(url) == 2


def test_after_the_one_click_the_policy_blocks_the_next_alert_and_the_notification_mail():
    u = User.objects.create_user(email="after@example.test", password=None)
    MarketingPreference.objects.create(user=u, unsubscribed_at=timezone.now())
    for kind in ("job_alert", "notification", "notification_digest"):
        assert policy.blocked_reason(u, u.email, kind) == "unsubscribed"
    assert policy.blocked_reason(u, u.email, "campaign_transactional") is None

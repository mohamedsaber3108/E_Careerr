"""A crash or a policy block must not lose a notification email or retry it for nothing (P10 review 1-3)."""
from datetime import datetime, timezone as tz
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone

from apps.core import task_locks
from apps.legal.models import MarketingPreference
from apps.notifications import campaigns, tasks
from apps.notifications.models import (
    CampaignDelivery, CampaignSend, CampaignTemplate, NotificationPreference, UserNotification,
)

User = get_user_model()
pytestmark = pytest.mark.django_db
SEND = "apps.emails.service.email_service.send_email"


@pytest.fixture(autouse=True)
def _clean():
    cache.clear()


def _note(email="n@example.test"):
    u = User.objects.create_user(email=email, password=None)
    return u, UserNotification.objects.create(user=u, notification_type="system", title="t", message="m")


def test_an_exception_while_sending_frees_the_claim_and_the_next_run_sends():
    _, n = _note()
    with mock.patch(SEND, side_effect=[RuntimeError("smtp down"), (True, "id")]) as send:
        with pytest.raises(RuntimeError):
            tasks.deliver_notification(n.pk)
        tasks.deliver_notification(n.pk)
    assert send.call_count == 2


def test_a_dead_worker_claim_is_short_and_a_confirmed_send_keeps_the_claim_long():
    _, n = _note("n2@example.test")
    seen = []
    real = task_locks.claim_once
    with mock.patch.object(tasks, "claim_once", side_effect=lambda name, ttl: seen.append(ttl) or real(name, ttl)), \
            mock.patch.object(tasks, "extend_claim") as extend, mock.patch(SEND, return_value=(True, "id")):
        tasks.deliver_notification(n.pk)
    assert seen == [tasks.CLAIM_TTL] and tasks.CLAIM_TTL <= 900
    extend.assert_called_once_with(f"notification-email:{n.pk}", tasks.SENT_TTL)


def test_unsubscribed_user_is_a_final_skip_without_retry():
    u, n = _note("n3@example.test")
    MarketingPreference.objects.create(user=u, unsubscribed_at=timezone.now())
    with mock.patch(SEND) as send, mock.patch.object(tasks.deliver_notification, "apply_async") as retry:
        tasks.deliver_notification(n.pk)
    send.assert_not_called()
    retry.assert_not_called()


def test_rate_cap_retries_after_the_window_not_after_two_minutes():
    u, n = _note("n4@example.test")
    with mock.patch("apps.emails.policy.blocked_reason", return_value="rate_cap"), \
            mock.patch(SEND) as send, mock.patch.object(tasks.deliver_notification, "apply_async") as retry:
        tasks.deliver_notification(n.pk)
    send.assert_not_called()
    assert retry.call_args.kwargs["countdown"] >= 3600


def test_digest_exception_frees_the_claim_and_does_not_stop_other_users():
    u = User.objects.create_user(email="d1@example.test", password=None)
    pref = NotificationPreference.objects.create(user=u, alert_frequency="daily", email_enabled=True)
    UserNotification.objects.create(user=u, notification_type="system", title="t", message="m")
    with mock.patch(SEND, side_effect=[RuntimeError("boom"), (True, "i")]) as send:
        assert tasks._send_digest_for_user(u, pref, 24) is False
        assert tasks._send_digest_for_user(u, pref, 24) is True
    assert send.call_count == 2


def test_campaign_policy_block_is_final_and_rate_cap_stays_pending():
    u = User.objects.create_user(email="c1@example.test", password=None)
    MarketingPreference.objects.create(user=u, email_marketing_opt_in=True, unsubscribed_at=timezone.now())
    tpl = CampaignTemplate.objects.create(name="T", subject_en="a", body_en="b", subject_ar="ج", body_ar="د",
                                          kind="transactional")
    send = CampaignSend.objects.create(template=tpl, segment_id=1, kind="transactional", audience_size=1)
    d = CampaignDelivery.objects.create(send=send, user=u)
    noon = datetime(2026, 12, 7, 12, 0, tzinfo=tz.utc)
    with mock.patch("apps.emails.policy.blocked_reason", return_value="rate_cap"), mock.patch(SEND) as mail:
        assert campaigns.deliver_one(d.pk, noon) == "pending"
    mail.assert_not_called()
    with mock.patch("apps.emails.policy.blocked_reason", return_value="unsubscribed"), mock.patch(SEND) as mail:
        assert campaigns.deliver_one(d.pk, noon) == "skipped"
    d.refresh_from_db()
    assert d.reason == "unsubscribed" and d.status == "skipped"

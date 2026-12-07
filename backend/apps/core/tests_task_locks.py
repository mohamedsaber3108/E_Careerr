"""AUDIT 12.7: scheduled tasks do not overlap, and retried sends do not send twice."""
import threading
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache

from apps.core import task_locks
from apps.core.task_locks import single_instance

User = get_user_model()


@pytest.fixture(autouse=True)
def _clean_cache():
    cache.clear()
    yield
    cache.clear()


def test_second_run_while_first_runs_does_nothing():
    calls = []
    inside = threading.Event()
    release = threading.Event()

    @single_instance("t.demo", ttl=60)
    def work():
        calls.append(1)
        inside.set()
        release.wait(5)
        return "done"

    first = {}
    t = threading.Thread(target=lambda: first.update(r=work()))
    t.start()
    assert inside.wait(5)
    assert work() is None  # overlapping run is skipped
    release.set()
    t.join(5)
    assert first["r"] == "done" and len(calls) == 1
    assert work() == "done" and len(calls) == 2  # lock was released


def test_lock_is_released_after_an_error_and_per_key_locks_are_independent():
    @single_instance("t.err", ttl=60, key=lambda k, **kw: k)
    def work(k, fail=False):
        if fail:
            raise RuntimeError("x")
        return k

    with pytest.raises(RuntimeError):
        work("a", fail=True)
    assert work("a") == "a"
    token = task_locks.acquire("t.err:a", 60)
    assert work("a") is None and work("b") == "b"
    task_locks.release("t.err:a", token)


def test_a_crashed_run_cannot_hold_the_lock_past_its_ttl():
    task_locks.acquire("t.ttl", 1)
    with mock.patch.object(cache, "add", wraps=cache.add) as add:
        assert task_locks.acquire("t.ttl", 1) is None
        assert add.call_count == 1
    cache.delete(task_locks.PREFIX + "t.ttl")
    assert task_locks.acquire("t.ttl", 1) is not None


def test_release_only_removes_its_own_lock():
    mine = task_locks.acquire("t.own", 60)
    cache.set(task_locks.PREFIX + "t.own", "someone-else", 60)
    task_locks.release("t.own", mine)
    assert cache.get(task_locks.PREFIX + "t.own") == "someone-else"


# Every scheduled task that must not overlap is wrapped: a held lock makes the task a no-op.
GUARDED = [
    ("apps.verification.tasks", "weekly_reverification", "verification.weekly_reverification", None),
    ("apps.verification.tasks", "daily_liveness_check", "verification.daily_liveness", None),
    ("apps.scraper.tasks", "verify_apply_urls", "scraper.verify_apply_urls", None),
    ("apps.payments.tasks", "expire_trials", "payments.expire_trials", None),
    ("apps.analytics.tasks", "resume_winback_sends", "analytics.resume_winback", None),
    ("apps.analytics.tasks", "send_due_reports", "analytics.send_due_reports", None),
    ("apps.notifications.tasks", "send_notification_digest", "notifications.digest", None),
    ("apps.notifications.tasks", "resume_campaign_sends", "notifications.campaign_resume", None),
    ("apps.monitoring.tasks", "send_security_summary", "monitoring.security_summary", None),
    ("apps.monitoring.tasks", "sweep_incidents", "monitoring.sweep_incidents", None),
]


def test_release_on_redis_is_one_atomic_compare_and_delete_not_get_then_delete():
    client = mock.MagicMock()
    client.encode.return_value = b"enc"
    fake = mock.MagicMock()
    fake.client = client
    fake.make_key.return_value = ":1:tasklock:v1:t.atomic"
    with mock.patch.object(task_locks, "cache", fake):
        task_locks.release("t.atomic", "tok")
    redis = client.get_client.return_value
    script, nkeys, key, arg = redis.eval.call_args.args
    assert "get" in script and "del" in script and nkeys == 1 and key == ":1:tasklock:v1:t.atomic" and arg == b"enc"
    fake.get.assert_not_called()
    fake.delete.assert_not_called()


@pytest.mark.parametrize("module,attr,lock,args", GUARDED)
def test_scheduled_tasks_skip_when_another_instance_holds_the_lock(module, attr, lock, args):
    import importlib

    task = getattr(importlib.import_module(module), attr)
    token = task_locks.acquire(lock, 60)
    assert token, "lock name in the task does not match"
    with mock.patch("django.db.models.query.QuerySet.iterator", side_effect=AssertionError("ran")):
        assert task.run(*(args or ())) is None
    task_locks.release(lock, token)


ONE_OFF = [
    ("apps.analytics.tasks", "send_winback", "analytics.send_winback:5", 5, 600),
    ("apps.notifications.tasks", "run_campaign_send", "notifications.campaign_send:5", 5, 600),
    ("apps.scraper.tasks", "scrape_single_source", "scraper.scrape_source:5", "5", 300),
]


@pytest.mark.parametrize("module,attr,lock,arg,delay", ONE_OFF)
def test_a_one_off_task_that_finds_its_lock_held_is_queued_again_not_lost(module, attr, lock, arg, delay):
    import importlib

    from celery.exceptions import Retry

    task = getattr(importlib.import_module(module), attr)
    token = task_locks.acquire(lock, 60)
    assert token, "lock name in the task does not match"
    with mock.patch("django.db.models.query.QuerySet.iterator", side_effect=AssertionError("ran")), \
            mock.patch.object(task, "retry", side_effect=Retry()) as retry:
        with pytest.raises(Retry):
            task.run(arg)
    retry.assert_called_once_with(countdown=delay)
    task_locks.release(lock, token)


def test_a_one_off_task_is_dropped_with_a_log_after_the_last_retry():
    from celery.exceptions import MaxRetriesExceededError

    from apps.analytics.tasks import send_winback

    token = task_locks.acquire("analytics.send_winback:7", 60)
    with mock.patch.object(send_winback, "retry", side_effect=MaxRetriesExceededError()):
        assert send_winback.run(7) is None
    task_locks.release("analytics.send_winback:7", token)


def test_a_one_off_task_with_a_free_lock_runs_once_and_does_not_retry():
    from apps.analytics.tasks import send_winback

    with mock.patch("apps.analytics.winback.send_draft", return_value={"sent": 1}) as send, \
            mock.patch.object(send_winback, "retry") as retry:
        assert send_winback.run(9) == {"sent": 1}
    send.assert_called_once_with(9)
    retry.assert_not_called()


@pytest.mark.django_db
def test_notification_email_is_sent_once_even_if_the_task_runs_twice():
    from apps.notifications.models import UserNotification
    from apps.notifications.tasks import deliver_notification

    u = User.objects.create_user(email="idem@example.test", password=None)
    n = UserNotification.objects.create(user=u, notification_type="system", title="t", message="m")
    with mock.patch("apps.emails.service.email_service.send_email", return_value=(True, "id")) as send:
        deliver_notification(n.pk)
        deliver_notification(n.pk)
    assert send.call_count == 1


@pytest.mark.django_db
def test_a_failed_notification_send_can_be_retried():
    from apps.notifications.models import UserNotification
    from apps.notifications.tasks import deliver_notification

    u = User.objects.create_user(email="idem2@example.test", password=None)
    n = UserNotification.objects.create(user=u, notification_type="system", title="t", message="m")
    with mock.patch("apps.emails.service.email_service.send_email", side_effect=[(False, None), (True, "id")]) as send, \
            mock.patch.object(deliver_notification, "apply_async"):
        deliver_notification(n.pk)
        deliver_notification(n.pk)
        deliver_notification(n.pk)
    assert send.call_count == 2


@pytest.mark.django_db
def test_digest_is_sent_once_per_period_and_retry_after_failure_works():
    from apps.notifications.models import NotificationPreference, UserNotification
    from apps.notifications.tasks import send_notification_digest

    u = User.objects.create_user(email="dig@example.test", password=None)
    NotificationPreference.objects.create(user=u, alert_frequency="daily", email_enabled=True)
    UserNotification.objects.create(user=u, notification_type="system", title="t", message="m")
    with mock.patch("apps.emails.service.email_service.send_email", side_effect=[(False, None), (True, "i"), (True, "i")]) as send:
        send_notification_digest()  # fails: claim handed back
        send_notification_digest()  # succeeds
        send_notification_digest()  # same day: nothing
    assert send.call_count == 2


@pytest.mark.django_db
def test_winback_and_campaign_deliveries_are_not_repeated_on_rerun():
    from datetime import datetime, timezone as tz

    from apps.analytics.models import WinbackDraft, WinbackTarget
    from apps.analytics import winback
    from apps.legal.models import MarketingPreference
    from apps.notifications import campaigns
    from apps.notifications.models import CampaignDelivery, CampaignSend, CampaignTemplate

    u = User.objects.create_user(email="wb@example.test", password=None)
    MarketingPreference.objects.create(user=u, email_marketing_opt_in=True)
    noon = datetime(2026, 12, 7, 12, 0, tzinfo=tz.utc)
    tpl = CampaignTemplate.objects.create(name="T", subject_en="a", body_en="b", subject_ar="ج", body_ar="د")
    send = CampaignSend.objects.create(template=tpl, segment_id=1, kind="marketing", audience_size=1)
    d = CampaignDelivery.objects.create(send=send, user=u)
    with mock.patch("apps.emails.service.email_service.send_email", return_value=(True, None)) as mail, \
            mock.patch("django.conf.settings.TIME_ZONE", "UTC"):
        campaigns.deliver_one(d.pk, noon)
        campaigns.deliver_one(d.pk, noon)
        campaigns.deliver_one(d.pk, noon)
    assert mail.call_count == 1

    draft = WinbackDraft.objects.create(kind="inactive_candidates", subject_en="s", body_en="b", subject_ar="س",
                                        body_ar="ب", status="approved")
    t = WinbackTarget.objects.create(draft=draft, user=u, group="send")
    with mock.patch("apps.emails.service.email_service.send_email", return_value=(True, None)) as mail, \
            mock.patch.object(winback.segments, "queryset", return_value=User.objects.all()):
        first = winback.deliver_one(t.pk)
        second = winback.deliver_one(t.pk)
    assert (first, second) == ("sent", "sent") and mail.call_count == 1

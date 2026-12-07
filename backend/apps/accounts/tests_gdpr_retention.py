"""Retention task (docs/go-live/RETENTION.md): behind the `data_retention` switch, default OFF."""
import datetime
import os
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.utils import timezone

from apps.accounts import retention
from apps.accounts.models_gdpr import DataExportRequest
from apps.accounts.tasks_gdpr import enforce_data_retention
from apps.core.models import FeatureFlag
from apps.events.models import EventLog
from apps.jobs.models import ApplyClick, Company, Job

User = get_user_model()
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _media(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path / "media")
    os.makedirs(settings.MEDIA_ROOT, exist_ok=True)
    cache.clear()


def _on(value=True):
    FeatureFlag.objects.update_or_create(key="data_retention", defaults={"label": "x", "is_enabled": value})
    cache.clear()


@pytest.fixture
def world():
    user = User.objects.create_user(email="ret@example.test", password="x")
    company = Company.objects.create(name="Acme", slug="acme")
    job = Job.objects.create(company=company, title="E", slug="ret-job", location="Cairo", location_type="onsite",
                             industry="technology", experience_level="mid", description="d",
                             posted_at=datetime.date.today(), direct_apply_url="https://a.example/1",
                             apply_url_verified=True, quality_state="direct_verified")
    old = timezone.now() - timedelta(days=800)
    new = timezone.now() - timedelta(days=5)

    clicks = [ApplyClick.objects.create(user=user, job=job) for _ in range(2)]
    ApplyClick.objects.filter(pk=clicks[0].pk).update(clicked_at=old)
    ApplyClick.objects.filter(pk=clicks[1].pk).update(clicked_at=new)

    events = [EventLog.objects.create(user=user, event_type="job_view", category="jobs") for _ in range(2)]
    EventLog.objects.filter(pk=events[0].pk).update(created_at=old)
    EventLog.objects.filter(pk=events[1].pk).update(created_at=new)

    path_old = default_storage.save("gdpr_exports/old.json", ContentFile(b"{}"))
    path_new = default_storage.save("gdpr_exports/new.json", ContentFile(b"{}"))
    ex_old = DataExportRequest.objects.create(user=user, status="expired", file_path=path_old)
    ex_new = DataExportRequest.objects.create(user=user, status="completed", file_path=path_new)
    DataExportRequest.objects.filter(pk=ex_old.pk).update(requested_at=old)
    DataExportRequest.objects.filter(pk=ex_new.pk).update(requested_at=new)
    return dict(user=user, clicks=clicks, events=events, ex_old=ex_old, ex_new=ex_new, path_old=path_old,
                path_new=path_new)


def test_switch_defaults_off_and_nothing_is_removed(world):
    assert enforce_data_retention() == {"enabled": False, "contact_messages": 0}
    assert ApplyClick.objects.count() == 2 and EventLog.objects.count() == 2 and DataExportRequest.objects.count() == 2


def test_switch_explicitly_off_removes_nothing(world):
    _on(False)
    assert enforce_data_retention() == {"enabled": False, "contact_messages": 0}
    assert ApplyClick.objects.count() == 2


def test_switch_on_removes_only_old_rows_and_files(world):
    _on()
    result = enforce_data_retention()
    assert result == {"enabled": True, "data_exports": 1, "apply_clicks": 1, "event_log": 1, "contact_messages": 0}
    assert list(ApplyClick.objects.values_list("pk", flat=True)) == [world["clicks"][1].pk]
    assert list(EventLog.objects.values_list("pk", flat=True)) == [world["events"][1].pk]
    assert not DataExportRequest.objects.filter(pk=world["ex_old"].pk).exists()
    assert DataExportRequest.objects.filter(pk=world["ex_new"].pk).exists()
    assert not default_storage.exists(world["path_old"]) and default_storage.exists(world["path_new"])


def test_a_user_under_legal_hold_is_skipped(world):
    from apps.legal.models import LegalHold

    LegalHold.objects.create(user=world["user"], reason="case")
    _on()
    result = enforce_data_retention()
    assert result == {"enabled": True, "data_exports": 0, "apply_clicks": 0, "event_log": 0, "contact_messages": 0}
    assert ApplyClick.objects.count() == 2


def test_periods_come_from_settings(world, settings):
    _on()
    settings.RETENTION_APPLY_CLICK_DAYS = 2
    settings.RETENTION_EVENT_LOG_DAYS = 2
    out = retention.enforce()
    assert out["apply_clicks"] == 2 and out["event_log"] == 2  # the 5-day-old rows are now past retention


def test_one_failing_rule_does_not_stop_the_others(world, monkeypatch):
    _on()

    def boom(now, held):
        raise RuntimeError("db down")

    monkeypatch.setattr(retention, "purge_apply_clicks", boom)
    out = retention.enforce()
    assert out["apply_clicks"] == -1 and out["event_log"] == 1 and out["data_exports"] == 1


def test_beat_schedule_has_the_task():
    from config.celery import app

    tasks = {v["task"] for v in app.conf.beat_schedule.values()}
    assert "apps.accounts.tasks_gdpr.enforce_data_retention" in tasks


# ------------------------------------------------------------------ contact messages (CONTACT_RETENTION_DAYS)


def _contact_note(email, age_days):
    from apps.core.contact import CONTACT_REF_PREFIX, sender_hash
    from apps.core.models import AdminNotification

    key = sender_hash(email)
    n = AdminNotification.objects.create(
        category="users", severity="info", title="Contact form: General inquiry", body=f"Email: {email}\n\nhello there",
        dedupe_key=f"contact:{key}:{age_days}", entity_ref=f"{CONTACT_REF_PREFIX}{key}", last_seen=timezone.now(),
    )
    AdminNotification.objects.filter(pk=n.pk).update(first_seen=timezone.now() - timedelta(days=age_days))
    return n


def test_contact_messages_older_than_365_days_are_removed_when_the_switch_is_on():
    from apps.core.models import AdminNotification

    old = _contact_note("old@example.test", 400)
    fresh = _contact_note("fresh@example.test", 30)
    other = AdminNotification.objects.create(category="health", severity="info", title="Other alert", dedupe_key="x:1", last_seen=timezone.now())
    AdminNotification.objects.filter(pk=other.pk).update(first_seen=timezone.now() - timedelta(days=900))
    # switch OFF: old contact messages are still purged, nothing else is touched
    assert enforce_data_retention() == {"enabled": False, "contact_messages": 1}
    assert not AdminNotification.objects.filter(pk=old.pk).exists()
    assert AdminNotification.objects.filter(pk=fresh.pk).exists() and AdminNotification.objects.filter(pk=other.pk).exists()
    old = _contact_note("old2@example.test", 400)
    _on()
    result = enforce_data_retention()
    assert result["contact_messages"] == 1
    assert not AdminNotification.objects.filter(pk=old.pk).exists()
    assert AdminNotification.objects.filter(pk=fresh.pk).exists()
    assert AdminNotification.objects.filter(pk=other.pk).exists()  # not a contact message: untouched


def test_the_contact_period_comes_from_the_setting(settings):
    from apps.core.models import AdminNotification

    settings.CONTACT_RETENTION_DAYS = 10
    _contact_note("a@example.test", 20)
    _contact_note("b@example.test", 5)
    assert retention.purge_contact_messages(timezone.now(), set()) == 1
    assert AdminNotification.objects.filter(entity_ref__startswith="contact:").count() == 1


def test_the_default_contact_period_is_365_days():
    assert retention.DEFAULT_CONTACT_DAYS == 365


def test_a_sender_under_legal_hold_keeps_their_contact_messages(world):
    from apps.core.models import AdminNotification
    from apps.legal.models import LegalHold

    _contact_note(world["user"].email, 500)
    LegalHold.objects.create(user=world["user"], reason="case")
    assert enforce_data_retention()["contact_messages"] == 0  # switch off: the hold still protects
    _on()
    assert enforce_data_retention()["contact_messages"] == 0
    assert AdminNotification.objects.filter(entity_ref__startswith="contact:").count() == 1

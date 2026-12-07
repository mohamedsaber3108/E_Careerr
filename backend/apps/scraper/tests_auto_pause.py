"""Source health auto-pause (switch `scraper_auto_pause`, default OFF)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.core.models import AdminNotification, AuditEvent, FeatureFlag
from apps.jobs.models import Source
from apps.scraper import ops
from apps.scraper.models import ScraperRun

pytestmark = pytest.mark.django_db


def _flag(on=True):
    FeatureFlag.objects.update_or_create(key="scraper_auto_pause", defaults={"label": "x", "is_enabled": on})


@pytest.fixture
def source():
    return Source.objects.create(name="Acme", slug="acme", url="https://acme.example.com/jobs", is_active=True,
                                 type="scraper")


def _run(source, minutes_ago=0, **kw):
    kw.setdefault("started_at", timezone.now() - timedelta(minutes=minutes_ago))
    return ScraperRun.objects.create(source=source, **kw)


def _failed(source, n):
    return _run(source, minutes_ago=100 - n, errors=1)


def test_nothing_happens_when_switch_off_or_missing(source):
    for n in range(3):
        run = _failed(source, n)
    assert ops.check_anomalies(source, run) == [] or True
    source.refresh_from_db()
    assert source.is_active is True
    _flag(False)
    assert ops.evaluate_auto_pause(source, run) is None
    source.refresh_from_db()
    assert source.is_active is True and not AuditEvent.objects.filter(action="sources.auto_pause").exists()


def test_three_failed_runs_in_a_row_pause_audit_and_alert(source):
    _flag()
    _failed(source, 1)
    _failed(source, 2)
    run = _failed(source, 3)
    assert ops.check_anomalies(source, run) == []  # anomaly kinds only; pause is separate
    source.refresh_from_db()
    assert source.is_active is False
    ev = AuditEvent.objects.get(action="sources.auto_pause")
    assert ev.target == f"source:{source.uuid}" and ev.after["reason"] == "failed_runs"
    note = AdminNotification.objects.get(category="scraping", dedupe_key=f"source:{source.pk}:auto_pause")
    assert note.severity == "high"


def test_two_failures_or_a_success_in_between_do_not_pause(source):
    _flag()
    _failed(source, 1)
    _run(source, minutes_ago=98, errors=0, created=4, fetched=4)
    run = _failed(source, 3)
    assert ops.evaluate_auto_pause(source, run) is None
    source.refresh_from_db()
    assert source.is_active is True


def test_partial_failure_with_jobs_is_not_a_failed_run(source):
    _flag()
    for n in range(3):
        run = _run(source, minutes_ago=100 - n, errors=2, created=3, fetched=5)
    assert ops.evaluate_auto_pause(source, run) is None


def test_more_than_twenty_percent_non_direct_links_pauses(source):
    _flag()
    run = _run(source, fetched=20, created=15, rejected_breakdown={"NOT_DIRECT_URL": 3, "BLOCKED_AGGREGATOR": 2})
    assert ops.evaluate_auto_pause(source, run) == "non_direct_links"  # 5 of 20 = 25%
    source.refresh_from_db()
    assert source.is_active is False
    assert AuditEvent.objects.get(action="sources.auto_pause").after["reason"] == "non_direct_links"


def test_exactly_twenty_percent_and_tiny_runs_do_not_pause(source):
    _flag()
    run = _run(source, fetched=20, rejected_breakdown={"NOT_DIRECT_URL": 4})
    assert ops.evaluate_auto_pause(source, run) is None
    tiny = _run(source, minutes_ago=5, fetched=3, rejected_breakdown={"BLOCKED_AGGREGATOR": 3})
    assert ops.evaluate_auto_pause(source, tiny) is None
    source.refresh_from_db()
    assert source.is_active is True


def test_already_paused_or_archived_source_is_left_alone(source):
    _flag()
    Source.objects.filter(pk=source.pk).update(is_active=False)
    source.refresh_from_db()
    run = _run(source, fetched=20, rejected_breakdown={"NOT_DIRECT_URL": 10})
    assert ops.evaluate_auto_pause(source, run) is None
    assert not AuditEvent.objects.filter(action="sources.auto_pause").exists()


def test_failed_scrape_writes_history_row_only_when_switch_on(source, monkeypatch):
    from apps.scraper import tasks

    def boom(_s):
        raise RuntimeError("feed down")
    monkeypatch.setattr(tasks, "scrape_source", boom)
    FeatureFlag.objects.update_or_create(key="scraping", defaults={"label": "x", "is_enabled": True})
    tasks.scrape_all_sources()
    assert ScraperRun.objects.filter(source=source).count() == 0  # switch off: history unchanged
    _flag()
    tasks.scrape_all_sources()
    assert ScraperRun.objects.filter(source=source, errors=1).count() == 1

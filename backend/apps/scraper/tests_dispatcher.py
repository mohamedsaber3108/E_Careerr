"""Scraper control center: per-source schedule (cron or interval) read by the beat dispatcher, global stop."""
from datetime import timedelta
from unittest import mock

import pytest
from django.utils import timezone

from apps.core.models import FeatureFlag
from apps.jobs.models import Source
from apps.scraper import schedule, tasks

pytestmark = pytest.mark.django_db


def _flag(key, on=True):
    FeatureFlag.objects.update_or_create(key=key, defaults={"label": "x", "is_enabled": on})


def _src(slug, cron="every 30m", ago_min=None, **kw):
    last = timezone.now() - timedelta(minutes=ago_min) if ago_min is not None else None
    return Source.objects.create(name=slug, slug=slug, url=f"https://{slug}.example.com", type="scraper",
                                 is_active=kw.pop("is_active", True), schedule_cron=cron, last_run_at=last, **kw)


# ---- schedule parsing ----

def test_interval_and_cron_specs():
    assert schedule.parse_interval("every 30m") == timedelta(minutes=30)
    assert schedule.parse_interval("Every 6 h") == timedelta(hours=6)
    assert schedule.parse_interval("every 2d") == timedelta(days=2)
    assert schedule.parse_interval("0 */6 * * *") is None
    for bad in ("every 5m", "every 31d", "every 0h"):
        with pytest.raises(ValueError):
            schedule.parse_interval(bad)
    assert schedule.is_valid("every 15m") and schedule.is_valid("*/20 * * * *")
    assert not schedule.is_valid("every 5m") and not schedule.is_valid("nonsense") and not schedule.is_valid("")


def test_next_run_and_due():
    now = timezone.now()
    assert schedule.next_run("every 30m", None, now) == now  # never ran: due now
    assert schedule.next_run("every 30m", now - timedelta(minutes=10), now) == now + timedelta(minutes=20)
    assert not schedule.is_due("every 30m", now - timedelta(minutes=10), now)
    assert schedule.is_due("every 30m", now - timedelta(minutes=31), now)
    hour_ago = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    assert schedule.is_due("0 * * * *", hour_ago, now)
    assert schedule.next_run("garbage", now, now) is None and not schedule.is_due("garbage", now, now)


# ---- dispatcher ----

def test_dispatcher_is_off_until_the_control_center_is_on():
    _src("a")
    with mock.patch.object(tasks.scrape_single_source, "delay") as delay:
        assert tasks.dispatch_due_sources() == {"skipped": "control_center_off"}
    delay.assert_not_called()


def test_dispatcher_queues_only_due_active_sources_and_reads_the_schedule_each_tick():
    _flag("scraper_control_center")
    due = _src("due", "every 30m", ago_min=45)
    not_due = _src("notdue", "every 30m", ago_min=10)
    paused = _src("paused", "every 30m", ago_min=45, is_active=False)
    archived = _src("archived", "every 30m", ago_min=45, archived_at=timezone.now())
    never = _src("never", "every 30m")
    with mock.patch.object(tasks.scrape_single_source, "delay") as delay:
        out = tasks.dispatch_due_sources()
    queued = {c.args[0] for c in delay.call_args_list}
    assert queued == {str(due.id), str(never.id)} and len(out["queued"]) == 2
    due.refresh_from_db()
    assert due.last_run_status == "queued" and due.last_run_at > timezone.now() - timedelta(minutes=1)
    # staff change the schedule in the console: the very next tick honors it, no restart
    Source.objects.filter(pk=not_due.pk).update(schedule_cron="every 15m", last_run_at=timezone.now() - timedelta(minutes=16))
    with mock.patch.object(tasks.scrape_single_source, "delay") as delay:
        tasks.dispatch_due_sources()
    assert {c.args[0] for c in delay.call_args_list} == {str(not_due.id)}
    for s in (paused, archived):
        s.refresh_from_db()
        assert s.last_run_status != "queued"


def test_a_source_is_claimed_once_two_ticks_cannot_queue_it_twice():
    _flag("scraper_control_center")
    _src("due", "every 30m", ago_min=45)
    with mock.patch.object(tasks.scrape_single_source, "delay") as delay:
        tasks.dispatch_due_sources()
        tasks.dispatch_due_sources()
    assert delay.call_count == 1


def test_global_stop_queues_nothing_and_new_runs_do_not_start():
    _flag("scraper_control_center")
    s = _src("due", "every 30m", ago_min=45)
    _flag("scraping", on=False)
    with mock.patch.object(tasks.scrape_single_source, "delay") as delay:
        assert tasks.dispatch_due_sources() == {"skipped": "scraping_stopped"}
    delay.assert_not_called()
    with mock.patch.object(tasks, "scrape_source") as scrape:
        assert tasks.scrape_single_source(str(s.id)) == {"skipped": "feature_disabled"}
        assert tasks.scrape_all_sources() == {"skipped": "feature_disabled"}
    scrape.assert_not_called()


def test_stop_pressed_during_a_sweep_lets_the_running_source_finish_and_starts_no_more():
    _flag("scraper_control_center")
    a, b = _src("a", ago_min=45), _src("b", ago_min=45)
    calls = []

    def fake_scrape(source):
        calls.append(source.slug)
        _flag("scraping", on=False)  # an admin presses stop-all while the first source is running
        return []

    with mock.patch.object(tasks, "scrape_source", side_effect=fake_scrape), \
         mock.patch.object(tasks, "process_and_store_jobs", return_value=0), \
         mock.patch("apps.core.flags.cache") as cache:
        cache.get.return_value = None
        tasks.scrape_all_sources()
    assert len(calls) == 1  # the one in progress completed, the next never started
    done = Source.objects.get(slug=calls[0])
    assert done.last_run_status == "success"
    other = Source.objects.exclude(pk=done.pk).get()
    assert other.last_run_status != "success"


def test_run_now_task_records_the_result_on_the_source():
    s = _src("one", ago_min=5)
    with mock.patch.object(tasks, "scrape_source", return_value=[{"title": "x"}]), \
         mock.patch.object(tasks, "_apply_quota", side_effect=lambda jobs, src: jobs), \
         mock.patch.object(tasks, "process_and_store_jobs", return_value=1):
        out = tasks.scrape_single_source(str(s.id))
    s.refresh_from_db()
    assert out["added"] == 1 and s.last_run_status == "success" and s.jobs_added_last_run == 1


def test_a_failed_run_is_recorded_as_failed_with_the_error():
    s = _src("bad", ago_min=5)
    with mock.patch.object(tasks, "scrape_source", side_effect=RuntimeError("feed down")):
        out = tasks.scrape_single_source(str(s.id))
    s.refresh_from_db()
    assert "feed down" in out["error"] and s.last_run_status == "failed" and s.error_count == 1


def test_beat_entries_exist():
    from config.celery import app

    names = {v["task"] for v in app.conf.beat_schedule.values()}
    assert "apps.scraper.tasks.dispatch_due_sources" in names
    from apps.scraper.management.commands.seed_beat_schedule import SCHEDULES

    assert any(t == "apps.scraper.tasks.dispatch_due_sources" for _n, t, _c in SCHEDULES)

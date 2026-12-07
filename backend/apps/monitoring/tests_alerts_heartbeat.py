"""AUDIT 12.13: alerts from the synthetic checks (3 failures in a row, error rate), one open alert per check,
cleared on recovery; and the Celery beat heartbeat."""
from datetime import timedelta
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import AdminNotification, FeatureFlag
from apps.core.safe_fetch import SafeFetchResult
from apps.monitoring import health_extra, heartbeat, incidents, synthetic, tasks
from apps.monitoring.models import Incident, SyntheticCheckResult

pytestmark = pytest.mark.django_db
FETCH = "apps.core.safe_fetch.safe_fetch"
SYN = dict(MONITORING_SYNTHETIC_ENABLED=True, FRONTEND_URL="https://app.example.test",
           ALLOWED_HOSTS=["app.example.test"], MONITORING_SYNTHETIC_CHECKS=None)


@pytest.fixture(autouse=True)
def _clean():
    cache.clear()
    FeatureFlag.objects.update_or_create(key="incident_center", defaults={"label": "i", "is_enabled": True})
    cache.clear()


def _res(code):
    return SafeFetchResult(url="x", final_url="x", status_code=code, headers={})


def _run(code, times=1):
    with mock.patch(FETCH, return_value=_res(code)):
        for _ in range(times):
            tasks.run_synthetic_checks()


def _alerts():
    return AdminNotification.objects.filter(category="health", entity_ref="synthetic").exclude(dedupe_key="error-rate")


# ── failures in a row ───────────────────────────────────────────────────

@override_settings(**SYN, MONITORING_ERROR_RATE_THRESHOLD=0)
def test_no_alert_before_the_third_failure_then_one_open_alert_per_check():
    _run(500, 2)
    assert _alerts().count() == 0 and Incident.objects.count() == 0
    _run(500)
    assert _alerts().count() == 3  # three configured checks, one alert each
    assert Incident.objects.filter(status="open").count() == 3
    _run(500, 3)  # keeps failing: no storm
    assert _alerts().count() == 3 and Incident.objects.count() == 3
    assert min(a.count for a in _alerts()) >= 2  # the same rows were touched again


@override_settings(**SYN, MONITORING_ERROR_RATE_THRESHOLD=0)
def test_a_failing_check_notifies_once_on_entering_the_state_and_adds_no_incident_lines():
    with mock.patch.object(synthetic.logger, "warning") as warn:
        _run(500, 3)
        first = warn.call_count
        lines = Incident.objects.first().entries.count()
        _run(500, 4)
    assert first == 3 and warn.call_count == 3  # three checks notified once each, nothing on the repeats
    assert Incident.objects.first().entries.count() == lines


def test_sweep_keeps_an_incident_open_for_an_alert_key_longer_than_200():
    from apps.monitoring.incidents import sweep_critical_alerts

    key = "k" * 260
    AdminNotification.objects.create(category="health", severity="critical", title="t", body="b",
                                     dedupe_key=key, last_seen=timezone.now())
    sweep_critical_alerts()
    inc = Incident.objects.get()
    sweep_critical_alerts()
    sweep_critical_alerts()
    inc.refresh_from_db()
    assert inc.status == "open" and Incident.objects.count() == 1
    assert not inc.entries.filter(kind="status").exists()  # never auto-resolved and reopened


@override_settings(**SYN, MONITORING_ERROR_RATE_THRESHOLD=0)
def test_a_pass_in_between_resets_the_run():
    _run(500, 2)
    _run(200)
    _run(500, 2)
    assert _alerts().count() == 0


@override_settings(**SYN, MONITORING_ERROR_RATE_THRESHOLD=0)
def test_recovery_resolves_alert_and_incident_and_a_new_run_reopens():
    _run(500, 3)
    _run(200)
    assert _alerts().exclude(status="resolved").count() == 0
    assert Incident.objects.exclude(status="resolved").count() == 0
    assert _alerts().filter(status="resolved").count() == 3
    _run(500, 3)
    assert _alerts().exclude(status="resolved").count() == 3  # a new run of failures opens fresh alerts
    assert Incident.objects.exclude(status="resolved").count() == 3


@override_settings(**SYN, MONITORING_ERROR_RATE_THRESHOLD=0, MONITORING_FAILURES_BEFORE_ALERT=1)
def test_the_run_length_is_a_setting():
    _run(500)
    assert _alerts().count() == 3


# ── error rate ──────────────────────────────────────────────────────────

def _results(passed, failed, minutes_ago=1, name="x"):
    when = timezone.now() - timedelta(minutes=minutes_ago)
    for i in range(passed + failed):
        SyntheticCheckResult.objects.create(name=f"{name}{i}", passed=i < passed, checked_at=when)


@override_settings(MONITORING_ERROR_RATE_THRESHOLD=0.5)
def test_error_rate_over_the_threshold_raises_one_alert_and_clears_below_it():
    _results(passed=2, failed=3)
    assert tasks.check_error_rate()["alert"] is True
    tasks.check_error_rate()
    tasks.check_error_rate()
    rows = AdminNotification.objects.filter(dedupe_key="error-rate")
    assert rows.count() == 1 and rows.get().count == 3 and "60%" in rows.get().title
    SyntheticCheckResult.objects.all().delete()
    _results(passed=9, failed=1)
    assert tasks.check_error_rate()["alert"] is False
    assert AdminNotification.objects.filter(dedupe_key="error-rate").exclude(status="resolved").count() == 0


@override_settings(MONITORING_ERROR_RATE_THRESHOLD=0.5)
def test_error_rate_ignores_few_runs_old_runs_and_the_link_sample():
    _results(passed=0, failed=3)  # fewer than 4 runs: no alert
    assert tasks.check_error_rate()["alert"] is False
    SyntheticCheckResult.objects.all().delete()
    _results(passed=0, failed=6, minutes_ago=60)  # outside the 15 minute window
    assert tasks.check_error_rate()["alert"] is False
    SyntheticCheckResult.objects.all().delete()
    for _ in range(6):
        SyntheticCheckResult.objects.create(name="direct_link_sample", passed=False)
    assert tasks.check_error_rate()["alert"] is False
    assert AdminNotification.objects.count() == 0


@override_settings(MONITORING_ERROR_RATE_THRESHOLD=0)
def test_error_rate_can_be_turned_off():
    _results(passed=0, failed=9)
    assert tasks.check_error_rate() == {"skipped": True}
    assert AdminNotification.objects.count() == 0


@override_settings(MONITORING_ERROR_RATE_THRESHOLD=0.8)
def test_error_rate_threshold_is_a_setting():
    _results(passed=2, failed=3)
    assert tasks.check_error_rate()["alert"] is False


# ── incident sweep ──────────────────────────────────────────────────────

def test_sweep_opens_one_incident_per_alert_and_closes_it_when_the_alert_is_resolved():
    a = AdminNotification.objects.create(category="health", severity="critical", title="DB down", dedupe_key="db")
    for _ in range(3):
        tasks.sweep_incidents()
    assert Incident.objects.count() == 1 and Incident.objects.get().status == "open"
    AdminNotification.objects.filter(pk=a.pk).update(status="resolved")
    tasks.sweep_incidents()
    assert Incident.objects.get().status == "resolved"


# ── beat heartbeat ──────────────────────────────────────────────────────

def test_heartbeat_unknown_ok_then_stale_after_five_minutes():
    assert heartbeat.beat_status()["status"] == "unknown"
    heartbeat.beat(now=1000.0)
    assert heartbeat.beat_status(now=1030.0) == {"status": "ok", "age_seconds": 30, "limit_seconds": 300}
    assert heartbeat.beat_status(now=1300.0)["status"] == "ok"
    assert heartbeat.beat_status(now=1301.0)["status"] == "stale"
    assert heartbeat.beat_status(now=1301.0)["age_seconds"] == 301


@override_settings(MONITORING_BEAT_STALE_SECONDS=120)
def test_stale_limit_is_a_setting():
    heartbeat.beat(now=1000.0)
    assert heartbeat.beat_status(now=1121.0)["status"] == "stale"


def test_the_beat_task_writes_the_heartbeat_and_is_scheduled_every_minute():
    assert tasks.beat_heartbeat() == {"ok": True}
    assert heartbeat.beat_status()["status"] == "ok"
    from config.celery import app

    entry = app.conf.beat_schedule["monitoring-beat-heartbeat"]
    assert entry["task"] == "apps.monitoring.tasks.beat_heartbeat"
    assert entry["schedule"].minute == set(range(60))
    assert entry["options"] == {"expires": 60}  # no pile-up in the queue while workers are down


def test_health_row_and_system_health_api_show_the_beat():
    assert health_extra.check_beat()["status"] == "warning"
    heartbeat.beat(now=timezone.now().timestamp() - 600)
    row = health_extra.check_beat()
    assert row["status"] == "error" and "silent" in row["message"] and "scheduler or worker" in row["message"].lower()
    heartbeat.beat()
    assert health_extra.check_beat()["status"] == "healthy"
    admin = get_user_model().objects.create_user(email="beat-admin@example.test", password=None, role="admin")
    c = APIClient()
    c.force_authenticate(admin)
    with mock.patch("apps.core.admin_api_health._live_checks", return_value=[]):
        d = c.get("/api/v1/admin-api/system-health/summary/").json()["data"]
    assert d["beat"]["status"] == "ok" and any(r["name"] == "Celery beat" for r in d["checks"])
    heartbeat.beat(now=timezone.now().timestamp() - 900)
    with mock.patch("apps.core.admin_api_health._live_checks", return_value=[]):
        d = c.get("/api/v1/admin-api/system-health/summary/").json()["data"]
    assert d["beat"]["status"] == "stale" and d["overall"] == "error"

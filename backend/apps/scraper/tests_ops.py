"""03-scraping tasks 2, 3 and 10: quotas, dead-letter, alerts, and the console endpoints that show them."""
from datetime import timedelta
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import AdminNotification, AuditEvent, FeatureFlag
from apps.jobs.models import Source
from apps.scraper import ops
from apps.scraper.models import ScraperDeadLetter, ScraperRun

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/admin-api/scraping/"


@pytest.fixture
def src():
    return Source.objects.create(name="Acme", slug="acme", url="https://acme.example.com/jobs", is_active=True)


@pytest.fixture
def admin():
    return User.objects.create_user(email="ops-adm@example.test", password=None, role="admin")


@pytest.fixture
def api(admin):
    FeatureFlag.objects.update_or_create(key="scraper_control_center", defaults={"label": "x", "is_enabled": True})
    FeatureFlag.objects.update_or_create(key="scraping", defaults={"label": "x", "is_enabled": True})
    c = APIClient()
    c.force_authenticate(admin)
    return c


def _run(source, fetched, created=0, hours_ago=1, **kw):
    when = timezone.now() - timedelta(hours=hours_ago)
    return ScraperRun.objects.create(source=source, started_at=when, finished_at=when, fetched=fetched,
                                     created=created, **kw)


# ---- task 2: quotas -------------------------------------------------------

def test_run_cap_none_without_limits(src):
    assert ops.run_cap(src) is None


def test_run_cap_uses_smallest_remaining(src):
    src.max_jobs_per_run, src.max_jobs_per_day, src.max_jobs_per_week = 50, 30, 100
    _run(src, 40, created=25, hours_ago=0)
    assert ops.run_cap(src) == 5  # day: 30 - 25


def test_global_cap_counts_all_sources(src):
    other = Source.objects.create(name="B", slug="b", url="https://b.example.com")
    FeatureFlag.objects.update_or_create(key="scraping", defaults={"label": "s", "is_enabled": True,
                                                                    "metadata": {ops.GLOBAL_CAP_KEY: 10}})
    _run(other, 9, created=9, hours_ago=0)
    assert ops.run_cap(src) == 1


def test_global_quota_endpoint_audited(api):
    r = api.put(BASE + "quotas/", {"global_max_jobs_per_day": 500, "reason": "budget"}, format="json")
    assert r.status_code == 200 and ops.global_daily_cap() == 500
    assert AuditEvent.objects.filter(action="sources.global_quota", reason="budget").exists()
    assert api.put(BASE + "quotas/", {"global_max_jobs_per_day": 0, "reason": "x"}, format="json").status_code == 400
    assert api.put(BASE + "quotas/", {"global_max_jobs_per_day": None}, format="json").status_code == 400


def test_schedule_next_run_in_list(api, src):
    src.schedule_cron = "0 3 * * *"
    src.save()
    row = api.get(BASE + "sources/").json()["data"]["results"][0]
    assert row["next_run_at"] is not None


# ---- task 2: dead letter, queue, history -----------------------------------

def test_failure_past_retry_budget_goes_to_dead_letter(src):
    src.error_count, src.retry_max = 1, 3
    ops.record_failure(src, RuntimeError("boom"))
    assert ScraperDeadLetter.objects.count() == 0
    src.error_count = 3
    ops.record_failure(src, RuntimeError("boom"))
    ops.record_failure(src, RuntimeError("boom again"))
    d = ScraperDeadLetter.objects.get()
    assert d.error == "boom again" and d.attempts == 3


def test_dead_letter_retry_and_dismiss(api, src):
    a = ScraperDeadLetter.objects.create(source=src, error="x", attempts=3)
    b = ScraperDeadLetter.objects.create(source=src, error="y", attempts=3)
    assert api.get(BASE + "dead-letter/").json()["data"]["count"] == 2
    assert api.post(f"{BASE}dead-letter/{a.uuid}/retry/", {}, format="json").status_code == 400
    with mock.patch("apps.core.admin_api_sources._enqueue") as enq:
        assert api.post(f"{BASE}dead-letter/{a.uuid}/retry/", {"reason": "fixed"}, format="json").status_code == 200
        assert enq.call_count == 1
        assert api.post(f"{BASE}dead-letter/{a.uuid}/retry/", {"reason": "again"}, format="json").status_code == 409
    assert api.post(f"{BASE}dead-letter/{b.uuid}/dismiss/", {"reason": "gone"}, format="json").status_code == 200
    a.refresh_from_db(), b.refresh_from_db()
    assert (a.status, b.status) == ("retried", "dismissed")
    assert AuditEvent.objects.filter(action__startswith="sources.dead_letter_").count() == 2


def test_queue_and_run_history(api, src):
    src.last_run_status = "running"
    src.save()
    _run(src, 10, created=4, errors=1)
    with mock.patch("apps.core.admin_api_sources._workers", return_value={"available": False, "names": [],
                                                                         "active": 0, "queued": 0}):
        q = api.get(BASE + "queue/").json()["data"]
    assert q["counts"]["running"] == 1 and q["workers"]["available"] is False and q["scraping_enabled"] is True
    runs = api.get(BASE + "runs/").json()["data"]
    assert runs["count"] == 1 and runs["results"][0]["created"] == 4
    assert api.get(BASE + "runs/?failed=1").json()["data"]["count"] == 1
    assert api.get(f"{BASE}runs/?source={src.uuid}").json()["data"]["count"] == 1


# ---- task 3: alerts --------------------------------------------------------

def test_count_anomaly_vs_seven_day_median(src):
    for h in (30, 28, 26):
        _run(src, 100, hours_ago=h)
    low = _run(src, 20, hours_ago=0)
    assert "count_anomaly" in ops.check_anomalies(src, low)
    n = AdminNotification.objects.get(dedupe_key=f"source:{src.pk}:count_anomaly")
    assert n.category == "scraping" and "median is 100" in n.body


def test_normal_count_no_alert(src):
    for h in (30, 28, 26):
        _run(src, 100, hours_ago=h)
    ok = _run(src, 120, hours_ago=0)
    assert ops.check_anomalies(src, ok) == []
    assert not AdminNotification.objects.exists()


def test_too_little_history_no_count_alert(src):
    _run(src, 100, hours_ago=30)
    assert ops.check_anomalies(src, _run(src, 1, hours_ago=0)) == []


def test_quality_drop_on_direct_apply_rate(src):
    for h in (30, 28, 26):
        _run(src, 50, hours_ago=h, direct_apply_candidates=10, direct_apply_verified=9)
    bad = _run(src, 50, hours_ago=0, direct_apply_candidates=10, direct_apply_verified=2)
    assert "quality_drop" in ops.check_anomalies(src, bad)


def test_degraded_run_alerts(src):
    assert ops.check_anomalies(src, _run(src, 5, hours_ago=0, degraded=True)) == ["quality_drop"]


def test_structure_change_alert_and_dedupe(src):
    assert ops.alert_structure_change("https://acme.example.com/jobs", "2026-12-01") is True
    assert ops.alert_structure_change("https://acme.example.com/jobs", "2026-12-02") is True
    n = AdminNotification.objects.get(dedupe_key=f"source:{src.pk}:structure_change")
    assert n.count == 2 and n.severity == "high"
    assert ops.alert_structure_change("https://unknown.example.org/x") is False


# ---- task 10: analytics ----------------------------------------------------

def test_analytics_endpoint(api, src):
    _run(src, 10, created=4, updated=1, duplicates=2, direct_apply_candidates=4, direct_apply_verified=3)
    _run(src, 5, errors=2)
    d = api.get(BASE + "analytics/?days=7").json()["data"]
    assert d["runs"] == {"total": 2, "failed": 1, "succeeded": 1}
    assert d["jobs"]["new"] == 4 and d["jobs"]["duplicates"] == 2 and d["jobs"]["fetched"] == 15
    assert d["direct_link_validity"] == 0.75
    assert d["per_source_per_day"][0]["source"] == "Acme"
    assert set(d["funnel"]) == {"impression", "view", "apply"}


def test_analytics_needs_permission(src):
    FeatureFlag.objects.update_or_create(key="scraper_control_center", defaults={"label": "x", "is_enabled": True})
    u = User.objects.create_user(email="nobody-an@example.test", password=None)
    c = APIClient()
    c.force_authenticate(u)
    assert c.get(BASE + "analytics/").status_code == 403

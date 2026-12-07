"""Re-verification at scale: capped batches, priority, per-host cap, time budget, no overlap, failure rule, run rows.

The engine is a fake and the clock is fake: nothing here touches the network or sleeps."""
import datetime
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.events.models import EventLog
from apps.jobs.models import Company, Job
from apps.verification import reverify
from apps.verification.models import ApplyLinkSetting

pytestmark = pytest.mark.django_db
WAIT = "apps.scraper.politeness.wait_for_url_host"
HOOK = "apps.verification.reverify.notify_admins_reverify_summary"


@pytest.fixture(autouse=True)
def _clean():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def company():
    return Company.objects.create(name="Acme", slug="acme-scale", domain="acme.example")


class FakeClock:
    """Each call to engine.verify_job moves time forward by `step` seconds."""

    def __init__(self, step=0.0):
        self.now, self.step = 0.0, step

    def __call__(self):
        return self.now


class FakeEngine:
    """verify_job like the real engine: a failed check also flips the job to rejected and takes its Apply flag."""

    def __init__(self, clock=None, outcomes=None, step=0.0):
        self.calls, self.clock, self.step = [], clock, step
        self.outcomes = outcomes or {}  # job pk -> "ok" | "404" | "timeout" | "503" | "raise"

    def verify_job(self, job):
        self.calls.append(job.pk)
        if self.clock:
            self.clock.now += self.step
        outcome = self.outcomes.get(job.pk, "ok")
        if outcome == "raise":
            raise TimeoutError("read timed out")
        if outcome == "ok":
            job.apply_url_verified = True
            job.apply_url_checked_at = timezone.now()  # the real engine saves the check time on success
            job.save(update_fields=["apply_url_verified", "apply_url_checked_at"])
            return SimpleNamespace(status="verified", http_status_code=200, ats_platform_detected="greenhouse")
        job.apply_url_verified = False
        job.quality_state, job.status = "rejected", "rejected"
        code = {"404": 404, "503": 503, "timeout": None}[outcome]
        return SimpleNamespace(status="rejected", http_status_code=code, ats_platform_detected="")


_n = 0


def _job(company, *, host="acme.example", hours_ago=48, verified=True, state="direct_verified"):
    global _n
    _n += 1
    checked = None if hours_ago is None else timezone.now() - datetime.timedelta(hours=hours_ago)
    return Job.objects.create(
        company=company, title=f"Dev {_n}", slug=f"scale-{_n}", location="Remote", location_type="remote",
        industry="technology", experience_level="mid", description="d", posted_at=datetime.date.today(),
        source_url=f"https://{host}/jobs/{_n}", direct_apply_url=f"https://{host}/jobs/{_n}",
        quality_state=state, apply_url_verified=verified, apply_url_checked_at=checked,
    )


def _run(engine, clock=None, **kw):
    with patch(WAIT), patch(HOOK):
        return reverify.run_reverification(engine=engine, **({"clock": clock} if clock else {}), **kw)


def _view(job, times=1):
    for _ in range(times):
        EventLog.objects.create(event_type="job_viewed", category="job", target_type="job", target_id=str(job.id))


# ── batches and priority ───────────────────────────────────────────────────────────────────────
def test_batch_is_capped_and_ordered_apply_shown_then_views_then_oldest(settings, company):
    settings.VERIFICATION_REVERIFY_BATCH_SIZE = 4
    settings.VERIFICATION_REVERIFY_PER_HOST_PER_RUN = 100
    plain_old = _job(company, hours_ago=500, verified=False, state="needs_verification")
    plain_viewed = _job(company, hours_ago=100, verified=False, state="needs_verification")
    _view(plain_viewed, 3)
    apply_old = _job(company, hours_ago=300)
    apply_viewed = _job(company, hours_ago=60)
    _view(apply_viewed, 5)
    apply_never = _job(company, hours_ago=None)
    apply_fresh = _job(company, hours_ago=2)  # not due
    engine = FakeEngine()
    out = _run(engine)
    # Apply shown first, most viewed first, then never-checked / oldest; the batch holds 4
    assert engine.calls == [apply_viewed.pk, apply_never.pk, apply_old.pk, plain_viewed.pk]
    assert apply_fresh.pk not in engine.calls and plain_old.pk not in engine.calls
    assert out["checked"] == 4 and out["stopped_by"] == "batch_end"


def test_view_ranking_uses_one_grouped_read_not_a_query_per_job(settings, company, django_assert_max_num_queries):
    settings.VERIFICATION_REVERIFY_PER_HOST_PER_RUN = 100
    jobs = [_job(company, hours_ago=100 + i) for i in range(15)]
    _view(jobs[3], 2)
    _view(jobs[9], 6)
    EventLog.objects.create(event_type="job_viewed", category="job", target_type="job", target_id="not-a-uuid")
    with django_assert_max_num_queries(3):  # grouped views read + candidate rows (+ nothing per job)
        picked = reverify.select_stale_jobs(24, 10, 100)
    assert [j.pk for j in picked][:2] == [jobs[9].pk, jobs[3].pk]


def test_old_views_do_not_count_as_recent(settings, company):
    settings.VERIFICATION_REVERIFY_PER_HOST_PER_RUN = 100
    a = _job(company, hours_ago=100)
    b = _job(company, hours_ago=200)
    _view(a, 4)
    EventLog.objects.filter(target_id=str(a.id)).update(created_at=timezone.now() - datetime.timedelta(days=30))
    engine = FakeEngine()
    _run(engine)
    assert engine.calls == [b.pk, a.pk]  # no recent views: oldest checked first


def test_one_host_gets_at_most_the_per_host_share_of_a_run(settings, company):
    settings.VERIFICATION_REVERIFY_BATCH_SIZE = 10
    settings.VERIFICATION_REVERIFY_PER_HOST_PER_RUN = 3
    busy = [_job(company, host="busy.example", hours_ago=100 + i) for i in range(8)]
    others = [_job(company, host=f"o{i}.example", hours_ago=50) for i in range(3)]
    engine = FakeEngine()
    _run(engine)
    hosts = [Job.objects.get(pk=pk).direct_apply_url.split("/")[2] for pk in engine.calls]
    assert hosts.count("busy.example") == 3
    assert {pk for pk in engine.calls if pk in {o.pk for o in others}} == {o.pk for o in others}
    assert len(engine.calls) == 6


def test_the_rest_of_the_queue_is_checked_by_the_next_runs(settings, company):
    settings.VERIFICATION_REVERIFY_BATCH_SIZE = 10
    settings.VERIFICATION_REVERIFY_PER_HOST_PER_RUN = 2
    jobs = [_job(company, host="one.example", hours_ago=100 + i) for i in range(5)]
    seen = []
    for _ in range(3):
        engine = FakeEngine()
        _run(engine)
        seen += engine.calls
    assert sorted(seen) == sorted(j.pk for j in jobs) and len(seen) == 5


def test_hosts_far_down_the_queue_are_not_starved_by_one_busy_host_at_the_top(settings, company):
    settings.VERIFICATION_REVERIFY_BATCH_SIZE = 5
    settings.VERIFICATION_REVERIFY_PER_HOST_PER_RUN = 2
    [_job(company, host="busy.example", hours_ago=500 + i) for i in range(30)]
    others = [_job(company, host=f"far{i}.example", hours_ago=30) for i in range(3)]
    engine = FakeEngine()
    _run(engine)
    assert {o.pk for o in others} <= set(engine.calls) and len(engine.calls) == 5


def test_a_shared_ats_board_gets_a_larger_share_than_an_ordinary_host(settings, company):
    settings.VERIFICATION_REVERIFY_BATCH_SIZE = 50
    settings.VERIFICATION_REVERIFY_PER_HOST_PER_RUN = 2
    settings.VERIFICATION_REVERIFY_PER_ATS_HOST_PER_RUN = 12
    [_job(company, host="boards.greenhouse.io", hours_ago=100 + i) for i in range(20)]
    [_job(company, host="plain.example", hours_ago=100 + i) for i in range(20)]
    engine = FakeEngine()
    _run(engine)
    hosts = [Job.objects.get(pk=pk).direct_apply_url.split("/")[2] for pk in engine.calls]
    assert hosts.count("boards.greenhouse.io") == 12 and hosts.count("plain.example") == 2


# ── time budget and overlap ────────────────────────────────────────────────────────────────────
def test_run_stops_when_the_time_budget_is_used_up(settings, company):
    settings.VERIFICATION_REVERIFY_TIME_BUDGET_SECONDS = 35
    settings.VERIFICATION_REVERIFY_PER_HOST_PER_RUN = 100
    jobs = [_job(company, hours_ago=100 + i) for i in range(10)]
    clock = FakeClock()
    engine = FakeEngine(clock=clock, step=10)
    out = _run(engine, clock)
    assert out["checked"] == 4 and out["stopped_by"] == "time_budget"  # t = 0, 10, 20, 30 are inside 35
    assert out["duration_seconds"] == 40.0
    untouched = [j for j in jobs if j.pk not in engine.calls]
    assert len(untouched) == 6
    for j in untouched:
        j.refresh_from_db()
        assert j.apply_url_checked_at < timezone.now() - datetime.timedelta(hours=24)  # still due for the next run


def test_a_run_never_overlaps_another_and_always_frees_the_lock(settings, company):
    _job(company)
    assert cache.add(reverify.LOCK_KEY, "1", 600)
    engine = FakeEngine()
    assert _run(engine) == {"skipped": "already_running"} and engine.calls == []
    cache.delete(reverify.LOCK_KEY)
    _run(engine)
    assert cache.get(reverify.LOCK_KEY) is None
    with patch.object(reverify, "select_stale_jobs", side_effect=RuntimeError("db down")):
        with pytest.raises(RuntimeError):
            _run(engine)
    assert cache.get(reverify.LOCK_KEY) is None  # a crash does not block the next hour


# ── failure rule ───────────────────────────────────────────────────────────────────────────────
def _fail_times(job, engine, n):
    for _ in range(n):
        Job.objects.filter(pk=job.pk).update(apply_url_checked_at=timezone.now() - datetime.timedelta(hours=48))
        _run(engine)
    job.refresh_from_db()
    return job


def test_apply_button_stays_until_k_consecutive_failures(settings, company):
    settings.VERIFICATION_REVERIFY_STRIKES = 3
    job = _job(company)
    engine = FakeEngine(outcomes={job.pk: "404"})
    job = _fail_times(job, engine, 2)
    assert job.apply_url_verified is True and job.quality_state == "direct_verified" and job.can_apply_direct
    job = _fail_times(job, engine, 1)
    assert job.quality_state == "broken" and job.apply_url_verified is False and not job.can_apply_direct


def test_k_of_one_removes_the_button_at_once_for_a_real_failure(settings, company):
    settings.VERIFICATION_REVERIFY_STRIKES = 1
    job = _job(company)
    job = _fail_times(job, FakeEngine(outcomes={job.pk: "404"}), 1)
    assert job.quality_state == "broken" and job.apply_url_verified is False


@pytest.mark.parametrize("outcome", ["raise", "timeout", "503"])
def test_a_single_timeout_or_server_error_never_demotes_even_with_k_of_one(settings, company, outcome):
    settings.VERIFICATION_REVERIFY_STRIKES = 1
    job = _job(company)
    engine = FakeEngine(outcomes={job.pk: outcome})
    job = _fail_times(job, engine, 1)
    assert job.quality_state == "direct_verified" and job.apply_url_verified is True and job.can_apply_direct
    job = _fail_times(job, engine, 1)  # the second one in a row does
    assert job.quality_state == "broken" and job.apply_url_verified is False


def test_a_success_between_timeouts_resets_the_count(settings, company):
    job = _job(company)
    job = _fail_times(job, FakeEngine(outcomes={job.pk: "raise"}), 1)
    job = _fail_times(job, FakeEngine(), 1)
    assert (job.field_provenance or {}).get("_reverify") is None
    job = _fail_times(job, FakeEngine(outcomes={job.pk: "raise"}), 1)
    assert job.quality_state == "direct_verified" and job.apply_url_verified is True


def test_the_strike_setting_is_the_one_the_quality_sweep_uses(settings):
    assert reverify._strike_limit() == 2
    settings.VERIFICATION_REVERIFY_STRIKES = 4
    assert reverify._strike_limit() == 4
    settings.VERIFICATION_REVERIFY_STRIKES = "junk"
    assert reverify._strike_limit() == 2
    settings.VERIFICATION_REVERIFY_STRIKES = 0
    assert reverify._strike_limit() == 2  # 0 or empty means the default, never "never demote" or "always demote"


# ── metric rows ────────────────────────────────────────────────────────────────────────────────
def test_every_run_leaves_a_metric_row_and_the_history_is_capped(settings, company):
    settings.VERIFICATION_REVERIFY_PER_HOST_PER_RUN = 100
    ok = _job(company)
    bad = _job(company)
    clock = FakeClock()
    out = _run(FakeEngine(clock=clock, step=3, outcomes={bad.pk: "raise"}), clock)
    for key in ("started_at", "checked", "ok", "failed_once", "demoted", "errors", "duration_seconds", "stopped_by"):
        assert key in out
    assert (out["checked"], out["ok"], out["errors"], out["failed_once"], out["duration_seconds"]) == (2, 1, 1, 1, 6.0)
    row = ApplyLinkSetting.objects.get(pk=1)
    assert row.last_reverify_summary["checked"] == 2 and len(row.last_reverify_summary["history"]) == 1
    for _ in range(reverify.RUN_HISTORY + 5):
        _run(FakeEngine())
    row.refresh_from_db()
    assert len(row.last_reverify_summary["history"]) == reverify.RUN_HISTORY
    assert ok.pk  # fixture used


def test_the_admin_endpoint_returns_the_run_rows(settings, company):
    from django.contrib.auth import get_user_model

    _job(company)
    _run(FakeEngine())
    admin = get_user_model().objects.create_user(email="scale-admin@example.test", password=None, role="admin")
    c = APIClient()
    c.force_authenticate(admin)
    data = c.get("/api/v1/admin-api/apply-link-policy/").json()["data"]
    assert len(data["reverify_runs"]) == 1 and data["reverify_runs"][0]["checked"] == 1
    assert "history" not in data["last_reverify"]["summary"]

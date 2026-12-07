"""Job Quality Engine cadence: unseen ladder, canonical kept, orphaned duplicates, broken re-check, caps, lock, admin counts."""
from datetime import date, timedelta
from types import SimpleNamespace
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag, PipelineHealth
from apps.jobs.models import Company, Job, Source
from apps.scraper import job_quality as jq
from apps.core import task_locks
from apps.scraper.tasks import sweep_stale_jobs

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/admin-api/scraping/"


def _flag(key, on=True):
    FeatureFlag.objects.update_or_create(key=key, defaults={"label": "x", "is_enabled": on})


@pytest.fixture
def company():
    return Company.objects.create(name="Acme", slug="acme")


@pytest.fixture
def source():
    return Source.objects.create(name="Acme", slug="acme", url="https://acme.example.com/jobs", type="scraper",
                                 is_active=True, last_success_at=timezone.now())


def _job(company, source, n, state="probably_active", age_days=0, **kw):
    j = Job.objects.create(
        title=f"Job {n}", slug=f"job-{n}", company=company, location="Cairo", location_type="onsite",
        industry="technology", experience_level="mid", description="d", source_url="https://x.example.com",
        source=source, posted_at=date.today(), quality_state=state, ats_job_id=f"id{n}", ats_platform="lever", **kw)
    Job.objects.filter(pk=j.pk).update(updated_at=timezone.now() - timedelta(days=age_days))
    j.refresh_from_db()
    return j


def _state(j):
    j.refresh_from_db()
    return j.quality_state


def test_everything_is_a_no_op_while_the_switch_is_off(company, source):
    j = _job(company, source, 1, "active", age_days=90)
    assert sweep_stale_jobs() == {"skipped": "feature_disabled"}
    _flag("job_quality_sweep", on=False)
    assert sweep_stale_jobs() == {"skipped": "feature_disabled"}
    assert _state(j) == "active" and not PipelineHealth.objects.filter(task_name="job_quality_sweep").exists()


def test_ladder_demote_then_stale_then_expired(company, source):
    _flag("job_quality_sweep")
    fresh = _job(company, source, 1, "active", age_days=3)
    verified = _job(company, source, 2, "direct_verified", age_days=15)
    old = _job(company, source, 3, "probably_active", age_days=31)
    out = sweep_stale_jobs()
    assert out["demoted"] == 1 and out["stale"] == 1
    assert _state(fresh) == "active"
    assert _state(verified) == "probably_active"
    assert verified.updated_at < timezone.now() - timedelta(days=14)  # demotion keeps the unseen clock
    assert _state(old) == "stale"
    # 31 days later the stale job is expired and no longer visible
    Job.objects.filter(pk=old.pk).update(updated_at=timezone.now() - timedelta(days=31))
    out = sweep_stale_jobs()
    old.refresh_from_db()
    assert out["expired"] == 1 and old.quality_state == "expired" and old.is_expired and old.expired_reason == "not_seen_in_source"
    assert not Job.objects.visible().filter(pk=old.pk).exists()


def test_settings_change_the_ladder(company, source, settings):
    _flag("job_quality_sweep")
    settings.JOB_UNSEEN_DEMOTE_DAYS = 5
    j = _job(company, source, 1, "active", age_days=6)
    sweep_stale_jobs()
    assert _state(j) == "probably_active"


def test_a_source_that_did_not_run_never_ages_its_jobs_and_employer_jobs_are_skipped(company):
    _flag("job_quality_sweep")
    down = Source.objects.create(name="Down", slug="down", url="https://d.example.com", type="scraper", is_active=True,
                                 last_success_at=timezone.now() - timedelta(days=80))
    a = _job(company, down, 1, "active", age_days=40)
    b = _job(company, None, 2, "active", age_days=40)
    out = sweep_stale_jobs()
    assert out["demoted"] == 0 and out["stale"] == 0
    assert _state(a) == "active" and _state(b) == "active"


def test_reseen_job_returns_from_every_rung(company, source):
    _flag("job_quality_sweep")
    j = _job(company, source, 1, "direct_verified", age_days=31)
    sweep_stale_jobs()
    assert _state(j) == "stale"
    j.mark_reseen()
    assert _state(j) in Job.QUALITY_VISIBLE_STATES


def test_canonical_is_kept_while_a_duplicate_is_still_seen(company, source):
    _flag("job_quality_sweep")
    canon = _job(company, source, 1, "probably_active", age_days=40)
    dup = _job(company, source, 2, "duplicate", age_days=1, field_provenance={"_duplicate_of": "0"})
    Job.objects.filter(pk=dup.pk).update(field_provenance={"_duplicate_of": str(canon.pk)})
    out = sweep_stale_jobs()
    assert out["kept_canonicals"] == 1 and out["stale"] == 0
    assert _state(canon) == "probably_active"


def test_orphaned_duplicate_gets_its_own_listing_back(company, source):
    _flag("job_quality_sweep")
    canon = _job(company, source, 1, "expired", age_days=1, is_expired=True)
    orphan = _job(company, source, 2, "duplicate", age_days=1)
    live_canon = _job(company, source, 3, "probably_active", age_days=1)
    kept = _job(company, source, 4, "duplicate", age_days=1)
    Job.objects.filter(pk=orphan.pk).update(field_provenance={"_duplicate_of": str(canon.pk)})
    Job.objects.filter(pk=kept.pk).update(field_provenance={"_duplicate_of": str(live_canon.pk)})
    out = sweep_stale_jobs()
    orphan.refresh_from_db()
    assert out["duplicates_restored"] == 1
    assert orphan.quality_state == "needs_verification" and orphan.field_provenance["_was_duplicate_of"] == str(canon.pk)
    assert _state(kept) == "duplicate"


def test_broken_links_are_rechecked_capped_and_only_working_ones_come_back(company, source):
    _flag("job_quality_sweep")
    good = _job(company, source, 1, "broken", direct_apply_url="https://acme.example.com/j/1", apply_url_verified=False)
    bad = _job(company, source, 2, "broken", direct_apply_url="https://acme.example.com/j/2")
    fresh = _job(company, source, 3, "broken", direct_apply_url="https://acme.example.com/j/3",
                 apply_url_checked_at=timezone.now())

    class Engine:
        def verify_job(self, job):
            job.status = "rejected" if job.pk == bad.pk else "active"
            return SimpleNamespace(status="verified" if job.pk == good.pk else "rejected")

    with mock.patch("apps.scraper.politeness.wait_for_url_host"):
        assert jq.recheck_broken(10, engine=Engine()) == 1
    assert _state(good) == "direct_verified" and _state(bad) == "broken" and _state(fresh) == "broken"
    bad.refresh_from_db()
    assert bad.status != "rejected" and bad.apply_url_verified is False and bad.apply_url_checked_at is not None


def test_batch_cap_limits_each_step(company, source, settings):
    _flag("job_quality_sweep")
    settings.JOB_QUALITY_BATCH_SIZE = 2
    for n in range(5):
        _job(company, source, n, "active", age_days=20)
    out = sweep_stale_jobs()
    assert out["demoted"] == 2 and out["batch"] == 2


def test_only_one_sweep_runs_at_a_time_and_the_lock_is_released(company, source):
    _flag("job_quality_sweep")
    token = task_locks.acquire(jq.LOCK_NAME, 60)
    assert token is not None
    assert sweep_stale_jobs() == {"skipped": "locked"}
    task_locks.release(jq.LOCK_NAME, token)
    assert "skipped" not in sweep_stale_jobs()  # the sweep released its own lock
    assert task_locks.acquire(jq.LOCK_NAME, 60) is not None


def test_sweep_records_the_run_for_the_admin_screen(company, source):
    _flag("job_quality_sweep")
    sweep_stale_jobs()
    sweep_stale_jobs()
    row = PipelineHealth.objects.get(task_name="job_quality_sweep")
    assert row.last_status == "success" and row.run_count == 2


def test_broken_job_has_no_apply_button(company, source):
    j = _job(company, source, 1, "broken", direct_apply_url="https://acme.example.com/j", apply_url_verified=True)
    assert j.can_apply_direct is False
    j.quality_state = "probably_active"
    assert j.can_apply_direct is True


def test_reverify_strike_limit_is_a_setting(settings):
    from apps.verification import reverify

    assert reverify._strike_limit() == 2
    settings.VERIFICATION_REVERIFY_STRIKES = 3
    assert reverify._strike_limit() == 3


# ---- admin counts ----

@pytest.fixture
def admin():
    _flag("scraper_control_center")
    return User.objects.create_user(email="adm-q2@example.test", password=None, role="admin")


def _client(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


def test_admin_counts_per_state_and_last_sweep(admin, company, source):
    _job(company, source, 1, "active")
    _job(company, source, 2, "active")
    _job(company, source, 3, "stale")
    r = _client(admin).get(BASE + "quality/")
    d = r.json()["data"]
    by = {c["state"]: c for c in d["counts"]}
    assert r.status_code == 200 and by["active"]["count"] == 2 and by["active"]["visible"] is True
    assert by["stale"]["count"] == 1 and by["stale"]["visible"] is False and by["broken"]["count"] == 0
    assert d["total"] == 3 and d["switch_on"] is False and d["last_sweep"] is None
    _flag("job_quality_sweep")
    sweep_stale_jobs()
    d = _client(admin).get(BASE + "quality/").json()["data"]
    assert d["switch_on"] is True and d["last_sweep"]["status"] == "success" and d["last_sweep"]["at"]


def test_admin_counts_need_the_console_switch_and_permission(admin):
    u = User.objects.create_user(email="v-q2@example.test", password=None)
    from apps.core.models import AdminRoleAssignment
    AdminRoleAssignment.objects.create(user=u, role="analyst")
    assert _client(u).get(BASE + "quality/").status_code == 403
    _flag("scraper_control_center", on=False)
    assert _client(admin).get(BASE + "quality/").status_code == 403

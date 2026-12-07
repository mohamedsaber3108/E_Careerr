"""Job quality engine: freshness sweep (stale) and employer-link review (pending_review).

Everything is behind the `job_quality_sweep` switch (default OFF): with it off nothing changes.
"""
from datetime import date, timedelta
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import AdminRoleAssignment, AuditEvent, FeatureFlag
from apps.jobs.models import Company, Job, Source
from apps.scraper.pipeline import employer_resolver as er
from apps.scraper.tasks import sweep_stale_jobs

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/admin-api/scraping/"


def _flag(key, on=True):
    FeatureFlag.objects.update_or_create(key=key, defaults={"label": "x", "is_enabled": on})


@pytest.fixture
def source():
    return Source.objects.create(name="Acme", slug="acme", url="https://acme.example.com/jobs", is_active=True,
                                 type="scraper", last_success_at=timezone.now())


@pytest.fixture
def company():
    return Company.objects.create(name="Acme", slug="acme")


def _job(company, source, n=1, state="probably_active", age_days=40):
    j = Job.objects.create(
        title=f"Job {n}", slug=f"job-{n}", company=company, location="Cairo", location_type="onsite",
        industry="technology", experience_level="mid", description="d", source_url="https://x.example.com",
        source=source, posted_at=date.today(), quality_state=state, ats_job_id=f"id{n}", ats_platform="lever")
    Job.objects.filter(pk=j.pk).update(updated_at=timezone.now() - timedelta(days=age_days))
    j.refresh_from_db()
    return j


def test_sweep_does_nothing_when_switch_off(company, source):
    j = _job(company, source)
    assert sweep_stale_jobs() == {"skipped": "feature_disabled"}
    _flag("job_quality_sweep", on=False)
    assert sweep_stale_jobs() == {"skipped": "feature_disabled"}
    j.refresh_from_db()
    assert j.quality_state == "probably_active"


def test_sweep_marks_old_visible_jobs_stale(company, source):
    _flag("job_quality_sweep")
    old = _job(company, source, 1)
    fresh = _job(company, source, 2, age_days=3)
    already = _job(company, source, 3, state="expired")
    assert sweep_stale_jobs()["stale"] == 1
    for j in (old, fresh, already):
        j.refresh_from_db()
    assert old.quality_state == "stale" and old.field_provenance[Job.STALE_PRIOR_KEY] == "probably_active"
    assert fresh.quality_state == "probably_active" and already.quality_state == "expired"
    assert not Job.objects.visible().filter(pk=old.pk).exists()


def test_sweep_respects_days_setting(company, source, settings):
    _flag("job_quality_sweep")
    settings.JOB_STALE_AFTER_DAYS = 60
    j = _job(company, source, age_days=40)
    assert sweep_stale_jobs()["stale"] == 0
    settings.JOB_STALE_AFTER_DAYS = 30
    assert sweep_stale_jobs()["stale"] == 1
    j.refresh_from_db()
    assert j.quality_state == "stale"


def test_source_that_did_not_run_never_hides_its_jobs(company):
    _flag("job_quality_sweep")
    broken = Source.objects.create(name="Down", slug="down", url="https://down.example.com", is_active=True,
                                   type="scraper", last_success_at=timezone.now() - timedelta(days=50))
    never = Source.objects.create(name="Never", slug="never", url="https://never.example.com", is_active=True,
                                  type="scraper")
    a, b = _job(company, broken, 1), _job(company, never, 2)
    assert sweep_stale_jobs()["stale"] == 0
    for j in (a, b):
        j.refresh_from_db()
        assert j.quality_state == "probably_active"


def test_stale_job_of_a_source_that_is_down_is_not_expired(company, source):
    from apps.scraper.job_quality import expire_stale

    ok = _job(company, source, 1, state="stale", age_days=40)  # source ran after the job went stale
    down = Source.objects.create(name="Down", slug="down", url="https://down.example.com", is_active=True,
                                 type="scraper", last_success_at=timezone.now() - timedelta(days=50))
    blocked = _job(company, down, 2, state="stale", age_days=40)
    assert expire_stale(100) == 1
    ok.refresh_from_db()
    blocked.refresh_from_db()
    assert ok.quality_state == "expired" and blocked.quality_state == "stale" and not blocked.is_expired


def test_reseen_stale_job_returns_to_prior_state(company, source):
    _flag("job_quality_sweep")
    j = _job(company, source, state="needs_verification")
    sweep_stale_jobs()
    j.refresh_from_db()
    assert j.quality_state == "stale"
    j.mark_reseen()
    j.refresh_from_db()
    assert j.quality_state == "needs_verification" and Job.STALE_PRIOR_KEY not in j.field_provenance
    # a normal re-seen job keeps the old behaviour and its updated_at moves forward
    k = _job(company, source, 2, state="active")
    k.mark_reseen()
    k.refresh_from_db()
    assert k.quality_state == "probably_active" and k.updated_at > timezone.now() - timedelta(minutes=1)


# ---- employer resolver hold -> pending_review ----

class _FakeJob:
    def __init__(self):
        self.direct_apply_url, self.apply_url_verified = "", False
        self.quality_state, self.legitimacy_flags, self.field_provenance = "needs_verification", [], {}

    def save(self, update_fields=None):
        pass


def _held(on):
    _flag("job_quality_sweep", on=on)
    job = _FakeJob()
    res = er.ResolverResult(url="https://jobs.lever.co/acme/9", confidence=0.5, method="ats_board")
    with mock.patch.object(er, "is_enabled", return_value=True):
        assert er.apply_resolution(job, res) == "held"
    return job


def test_low_confidence_hold_is_pending_review_only_when_switch_on():
    assert _held(True).quality_state == "pending_review"
    assert _held(False).quality_state == "needs_verification"


# ---- admin review list ----

@pytest.fixture
def admin():
    return User.objects.create_user(email="adm-q@example.test", password=None, role="admin")


@pytest.fixture
def viewer():
    u = User.objects.create_user(email="viewer-q@example.test", password=None)
    AdminRoleAssignment.objects.create(user=u, role="analyst")
    return u


def _client(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


@pytest.fixture
def pending(company, source):
    j = _job(company, source, state="pending_review", age_days=0)
    j.legitimacy_flags = [er.HELD_FLAG]
    j.field_provenance = {"employer_resolution": {"url": "https://jobs.lever.co/acme/9", "confidence": 0.6,
                                                  "method": "ats_board", "evidence": {}}}
    j.save(update_fields=["legitimacy_flags", "field_provenance"])
    return j


def test_list_needs_both_switches_and_permission(admin, viewer, pending):
    assert _client(admin).get(BASE + "pending-review/").status_code == 403  # both off
    _flag("scraper_control_center")
    assert _client(admin).get(BASE + "pending-review/").status_code == 403  # quality switch off
    _flag("job_quality_sweep")
    assert _client(viewer).get(BASE + "pending-review/").status_code == 403  # no permission
    r = _client(admin).get(BASE + "pending-review/")
    assert r.status_code == 200
    row = r.json()["data"]["results"][0]
    assert row["uuid"] == str(pending.uuid) and row["candidate_url"] == "https://jobs.lever.co/acme/9"


def test_accept_sets_unverified_link_and_audits(admin, pending):
    _flag("scraper_control_center")
    _flag("job_quality_sweep")
    url = BASE + f"pending-review/{pending.uuid}/decide/"
    assert _client(admin).post(url, {"action": "accept"}, format="json").status_code == 400  # reason needed
    r = _client(admin).post(url, {"action": "accept", "reason": "board matches"}, format="json")
    assert r.status_code == 200
    pending.refresh_from_db()
    assert pending.direct_apply_url == "https://jobs.lever.co/acme/9"
    assert pending.apply_url_verified is False and pending.quality_state == "needs_verification"
    assert er.HELD_FLAG not in pending.legitimacy_flags
    assert AuditEvent.objects.filter(action="sources.pending_review_accept").exists()
    assert _client(admin).post(url, {"action": "reject", "reason": "x"}, format="json").status_code == 409


def test_reject_drops_candidate(admin, pending):
    _flag("scraper_control_center")
    _flag("job_quality_sweep")
    r = _client(admin).post(BASE + f"pending-review/{pending.uuid}/decide/",
                            {"action": "reject", "reason": "wrong employer"}, format="json")
    assert r.status_code == 200
    pending.refresh_from_db()
    assert pending.direct_apply_url == "" and pending.quality_state == "needs_verification"
    assert pending.field_provenance["employer_resolution"]["decision"]["action"] == "reject"
    assert AuditEvent.objects.filter(action="sources.pending_review_reject").exists()

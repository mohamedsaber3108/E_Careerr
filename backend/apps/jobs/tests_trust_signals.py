"""Spec 14 E1: visible trust on job cards and job pages (still open, checked N hours ago, repost count, ghost warning)."""
import datetime
from unittest.mock import MagicMock, patch

import pytest
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag
from apps.jobs import trust
from apps.jobs.models import Company, Job, Source
from apps.scraper.orchestrator import ScraperOrchestrator
from apps.verification import reverify

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _fresh_cache():
    cache.clear()
    yield
    cache.clear()


def _job(slug, *, checked_hours=5, verified=True, **extra):
    company = Company.objects.create(name=f"Trust {slug}", slug=f"trust-{slug}")
    fields = dict(
        company=company, title="Backend Engineer", slug=slug, location="Cairo",
        location_type="onsite", industry="technology", experience_level="senior",
        description="A real description of the role.", source_url="https://board.example/l/1",
        direct_apply_url="https://acme.example/careers/1", apply_url_verified=verified,
        apply_url_checked_at=timezone.now() - datetime.timedelta(hours=checked_hours),
        posted_at=datetime.date.today(), quality_state="direct_verified",
        ats_platform="greenhouse", ats_job_id=f"gh-{slug}",
    )
    fields.update(extra)
    return Job.objects.create(**fields)


def _switch(on):
    FeatureFlag.objects.update_or_create(key=trust.SWITCH, defaults={"is_enabled": on, "category": "catalogue", "label": "x"})
    cache.clear()


# ---- the signals --------------------------------------------------------------------------------------------

def test_a_fresh_verified_job_says_still_open_with_the_hours():
    s = trust.trust_signals(_job("fresh", checked_hours=5))
    assert s["still_open"] is True
    assert s["checked_hours_ago"] == 5
    assert s["repost_count"] == 0 and s["ghost_warning"] is None


def test_an_unverified_job_is_never_called_open():
    s = trust.trust_signals(_job("unverified", verified=False))
    assert s["still_open"] is False and s["checked_hours_ago"] is None and s["checked_at"] is None


def test_an_expired_job_is_never_called_open():
    s = trust.trust_signals(_job("expired", is_expired=True))
    assert s["still_open"] is False


def test_a_job_with_no_check_date_is_never_called_open():
    s = trust.trust_signals(_job("nodate", apply_url_checked_at=None))
    assert s["still_open"] is False and s["checked_hours_ago"] is None


def test_a_failed_last_check_is_not_still_open_and_warns_softly():
    job = _job("failed", field_provenance={trust.REVERIFY_KEY: {"consecutive_failures": 1}})
    s = trust.trust_signals(job)
    assert s["still_open"] is False
    assert s["ghost_warning"] == trust.GHOST_CHECK_FAILED


def test_the_reverify_key_is_the_one_the_verifier_writes():
    assert trust.REVERIFY_KEY == reverify.PROVENANCE_KEY


def test_reposts_warn_only_from_the_threshold():
    assert trust.trust_signals(_job("r2", repost_count=2))["ghost_warning"] is None
    s = trust.trust_signals(_job("r3", repost_count=3))
    assert s["ghost_warning"] == trust.GHOST_REPOSTED and s["repost_count"] == 3 and s["still_open"] is True


@override_settings(JOB_GHOST_REPOST_THRESHOLD=5)
def test_the_threshold_is_a_setting():
    assert trust.trust_signals(_job("r4", repost_count=4))["ghost_warning"] is None
    assert trust.trust_signals(_job("r5", repost_count=5))["ghost_warning"] == trust.GHOST_REPOSTED


@override_settings(JOB_GHOST_REPOST_THRESHOLD="nonsense")
def test_a_bad_threshold_setting_falls_back_to_the_default():
    assert trust.repost_threshold() == trust.DEFAULT_REPOST_THRESHOLD


@override_settings(JOB_GHOST_REPOST_THRESHOLD=0)
def test_the_threshold_is_never_below_two():
    assert trust.repost_threshold() == 2


# ---- counting reposts ---------------------------------------------------------------------------------------

def _aged(job, days=10):
    Job.objects.filter(pk=job.pk).update(created_at=timezone.now() - datetime.timedelta(days=days))
    job.refresh_from_db()
    return job


def test_a_new_id_on_the_same_ats_counts_once():
    job = _aged(_job("c1"))
    assert job.record_repost("gh-new-1", "greenhouse") is True
    assert job.record_repost("gh-new-1", "greenhouse") is False  # the same id again is the same repost
    assert job.record_repost("gh-new-2", "greenhouse") is True
    job.refresh_from_db()
    assert job.repost_count == 2


def test_the_same_id_an_empty_id_or_another_platform_never_counts():
    job = _aged(_job("c2"))
    assert job.record_repost(job.ats_job_id, "greenhouse") is False
    assert job.record_repost("", "greenhouse") is False
    assert job.record_repost("lever-1", "lever") is False  # another source showing the role is not a repost
    job.refresh_from_db()
    assert job.repost_count == 0


def test_identical_vacancies_opened_the_same_week_are_not_reposts():
    job = _job("c3")  # created just now
    assert job.record_repost("gh-other-opening", "greenhouse") is False
    job.refresh_from_db()
    assert job.repost_count == 0


def test_the_counter_keeps_only_the_last_50_ids():
    job = _aged(_job("c4"))
    for i in range(60):
        job.record_repost(f"gh-x-{i}", "greenhouse")
    job.refresh_from_db()
    assert job.repost_count == Job.REPOST_IDS_KEPT == len(job.field_provenance[Job.REPOST_IDS_KEY])


def test_counting_a_repost_keeps_the_other_provenance():
    job = _aged(_job("c5", field_provenance={"title": {"value": "x"}}))
    job.record_repost("gh-new", "greenhouse")
    job.refresh_from_db()
    assert job.field_provenance["title"] == {"value": "x"}


# ---- the scraper path ---------------------------------------------------------------------------------------

def _scrape(source, ats_job_id):
    row = {
        "title": "Backend Engineer", "location": "Remote", "ats_platform": "greenhouse", "ats_job_id": ats_job_id,
        "description": "A real job description that is long enough to clear the legitimacy content check here.",
        "direct_apply_url": f"https://boards.greenhouse.io/testcorp/jobs/{ats_job_id}", "company_slug": "testcorp",
    }
    with patch("apps.scraper.orchestrator.greenhouse.fetch_greenhouse_jobs", return_value=[row]), \
            patch("apps.scraper.orchestrator.verify_url_live", return_value=True), \
            patch("apps.scraper.orchestrator.VerificationEngine", MagicMock()), \
            patch("apps.search.service.SearchService", MagicMock()):
        return ScraperOrchestrator().scrape_source(source)


def test_a_scrape_that_sees_the_role_under_a_new_id_counts_a_repost_and_adds_no_second_job():
    source = Source.objects.create(name="TestCorp", slug="testcorp-greenhouse",
                                   url="https://boards.greenhouse.io/testcorp", ats_platform="greenhouse", is_active=True)
    _scrape(source, "gh-1")
    assert Job.objects.count() == 1
    first = _aged(Job.objects.get())
    _scrape(source, "gh-1")  # the same id again: seen again, not a repost
    _scrape(source, "gh-2")  # a new id for the same role
    _scrape(source, "gh-2")  # and again: still one repost
    first.refresh_from_db()
    assert Job.objects.count() == 1
    assert first.repost_count == 1


# ---- the API ------------------------------------------------------------------------------------------------

def _rows(resp):
    body = resp.json()
    body = body.get("data", body)
    return body.get("results", body) if isinstance(body, dict) else body


def test_the_list_and_the_page_show_no_trust_block_while_the_switch_is_off():
    job = _job("api-off", repost_count=4)
    seeded = FeatureFlag.objects.get(key=trust.SWITCH)  # payments 0019 seeds the row
    assert seeded.is_enabled is False and seeded.category == "catalogue"
    assert all(r.get("trust") is None for r in _rows(APIClient().get("/api/v1/jobs/")))
    detail = APIClient().get(f"/api/v1/jobs/{job.slug}/").json()
    assert (detail.get("data", detail)).get("trust") is None
    FeatureFlag.objects.filter(key=trust.SWITCH).delete()  # a database with no row behaves the same: OFF
    cache.clear()
    detail = APIClient().get(f"/api/v1/jobs/{job.slug}/").json()
    assert (detail.get("data", detail)).get("trust") is None


def test_the_list_and_the_page_carry_the_trust_block_when_the_switch_is_on():
    job = _job("api-on", checked_hours=7, repost_count=4)
    _switch(True)
    rows = [r for r in _rows(APIClient().get("/api/v1/jobs/")) if r["slug"] == job.slug]
    assert rows and rows[0]["trust"]["repost_count"] == 4
    assert rows[0]["trust"]["ghost_warning"] == trust.GHOST_REPOSTED
    detail = APIClient().get(f"/api/v1/jobs/{job.slug}/").json()
    t = detail.get("data", detail)["trust"]
    assert t["still_open"] is True and t["checked_hours_ago"] == 7 and t["repost_count"] == 4

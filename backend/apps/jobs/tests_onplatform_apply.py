"""O19-8.3: on-platform apply only where the employer allows it.

POST /api/v1/jobs/<slug>/submit-application/ creates a JobApplication only
for a job mirrored from a published employer JobPosting. A scraped job, or
a posting that is paused or closed, is refused with 403 and no row.
"""
import datetime

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.employers.models import EmployerProfile, JobApplication, JobPosting
from apps.jobs.models import Company, Job, Source

User = get_user_model()
pytestmark = pytest.mark.django_db


@pytest.fixture
def company():
    return Company.objects.create(name="Acme", slug="acme-onplatform", industry="technology", is_active=True)


@pytest.fixture
def employer(company):
    user = User.objects.create_user(email="op-employer@test.com", password="pw12345x", role="employer")
    return EmployerProfile.objects.create(user=user, company=company, job_title="Recruiter", is_verified=True)


@pytest.fixture
def candidate_client():
    user = User.objects.create_user(email="op-candidate@test.com", password="pw12345x")
    c = APIClient()
    c.force_authenticate(user=user)
    return c


def make_job(company, slug):
    source = Source.objects.create(name=f"Src {slug}", slug=f"src-{slug}", url="https://example.com")
    return Job.objects.create(
        title="Backend Engineer", slug=slug, company=company,
        location="Cairo", location_type="onsite", industry="technology",
        experience_level="mid", source_url=f"https://board.example.net/{slug}", source=source,
        status="active", posted_at=datetime.date(2026, 1, 1),
    )


def make_posting(employer, company, job, status):
    return JobPosting.objects.create(
        employer=employer, company=company, mirrored_job=job,
        title=job.title, description="desc", requirements="reqs",
        apply_url="https://careers.example.com/apply", employment_type="full_time",
        experience_level="mid", remote_type="onsite", location="Cairo",
        status=status,
    )


def submit(client, job):
    return client.post(f"/api/v1/jobs/{job.slug}/submit-application/", {"custom_form_responses": {}}, format="json")


def test_scraped_job_refused_and_no_row(candidate_client, company):
    job = make_job(company, "scraped-op")
    resp = submit(candidate_client, job)
    assert resp.status_code == 403
    assert resp.json()["errors"]["code"] == "on_platform_apply_not_offered"
    assert not JobApplication.objects.filter(job=job).exists()


@pytest.mark.parametrize("posting_status", ["paused", "closed", "draft", "pending_review", "rejected"])
def test_posting_not_published_refused(candidate_client, company, employer, posting_status):
    job = make_job(company, f"posting-{posting_status}")
    make_posting(employer, company, job, posting_status)
    resp = submit(candidate_client, job)
    assert resp.status_code == 403
    assert not JobApplication.objects.filter(job=job).exists()


def test_published_posting_accepts(candidate_client, company, employer):
    job = make_job(company, "published-op")
    make_posting(employer, company, job, "published")
    resp = submit(candidate_client, job)
    assert resp.status_code == 201
    assert JobApplication.objects.filter(job=job).count() == 1


def test_anonymous_refused(company, employer):
    job = make_job(company, "anon-op")
    make_posting(employer, company, job, "published")
    resp = submit(APIClient(), job)
    assert resp.status_code in (401, 403)
    assert not JobApplication.objects.filter(job=job).exists()


@pytest.mark.parametrize("posting_status,expected", [(None, False), ("paused", False), ("closed", False), ("published", True)])
def test_job_json_flag_matches_the_gate(company, employer, posting_status, expected):
    job = make_job(company, f"flag-{posting_status or 'none'}")
    if posting_status:
        make_posting(employer, company, job, posting_status)
    job.refresh_from_db()
    assert job.offers_on_platform_apply is expected
    data = APIClient().get(f"/api/v1/jobs/{job.slug}/").json()["data"]
    assert data["on_platform_apply"] is expected


@pytest.mark.parametrize("days,expected", [(-1, False), (0, True), (5, True)])
def test_deadline_closes_on_platform_apply(candidate_client, company, employer, days, expected):
    from django.utils import timezone
    job = make_job(company, f"deadline-{days}")
    job.deadline = timezone.localdate() + datetime.timedelta(days=days)
    job.save(update_fields=["deadline"])
    make_posting(employer, company, job, "published")
    job.refresh_from_db()
    assert job.offers_on_platform_apply is expected
    assert APIClient().get(f"/api/v1/jobs/{job.slug}/").json()["data"]["on_platform_apply"] is expected
    resp = submit(candidate_client, job)
    if expected:
        assert resp.status_code == 201
    else:
        assert resp.status_code == 403
        assert resp.json()["errors"]["code"] == "on_platform_apply_not_offered"
        assert not JobApplication.objects.filter(job=job).exists()


def test_expired_flag_closes_on_platform_apply(candidate_client, company, employer):
    job = make_job(company, "expired-flag")
    job.is_expired = True
    job.save(update_fields=["is_expired"])
    make_posting(employer, company, job, "published")
    job.refresh_from_db()
    assert job.offers_on_platform_apply is False
    assert submit(candidate_client, job).status_code in (403, 404)
    assert not JobApplication.objects.filter(job=job).exists()


def test_detail_hides_raw_source_url_from_visitors(company, candidate_client):
    from apps.core.models import AdminRoleAssignment
    job = make_job(company, "src-url-hidden")
    url = f"/api/v1/jobs/{job.slug}/"
    assert APIClient().get(url).json()["data"]["source_url"] is None
    assert candidate_client.get(url).json()["data"]["source_url"] is None
    mgr = User.objects.create_user(email="src-url-mgr@test.com", password="pw12345x")
    AdminRoleAssignment.objects.create(user=mgr, role="source_manager")
    c = APIClient()
    c.force_authenticate(user=mgr)
    assert c.get(url).json()["data"]["source_url"] == job.source_url


def test_list_and_similar_hide_raw_source_url(company):
    from apps.core.models import AdminRoleAssignment
    a = make_job(company, "src-list-a")
    make_job(company, "src-list-b")
    rows = APIClient().get("/api/v1/jobs/?page_size=10").json()["data"]["results"]
    assert rows and all(r.get("source_url") is None for r in rows)
    detail = APIClient().get(f"/api/v1/jobs/{a.slug}/").json()["data"]
    assert all(r.get("source_url") is None for r in detail.get("similar_jobs") or [])
    mgr = User.objects.create_user(email="src-list-mgr@test.com", password="pw12345x")
    AdminRoleAssignment.objects.create(user=mgr, role="source_manager")
    c = APIClient()
    c.force_authenticate(user=mgr)
    rows = c.get("/api/v1/jobs/?page_size=10").json()["data"]["results"]
    assert all(r["source_url"] for r in rows)


def test_native_quick_apply_kill_switch_refuses_with_no_row(candidate_client, company, employer):
    """Spec 06 task 4: the free Quick Apply can be switched off in the admin; it is on when no flag row exists."""
    from apps.core.flags import clear_cache
    from apps.core.models import FeatureFlag

    job = make_job(company, "killswitch-op")
    make_posting(employer, company, job, "published")
    FeatureFlag.objects.update_or_create(key="native_quick_apply", defaults={"label": "Quick Apply", "is_enabled": False})
    clear_cache("native_quick_apply")
    resp = submit(candidate_client, job)
    assert resp.status_code == 403
    assert JobApplication.objects.filter(job=job).count() == 0
    body = candidate_client.get(f"/api/v1/jobs/{job.slug}/").json()
    assert (body.get("data", body))["native_quick_apply"] is False
    FeatureFlag.objects.filter(key="native_quick_apply").update(is_enabled=True)
    clear_cache("native_quick_apply")
    assert submit(candidate_client, job).status_code == 201

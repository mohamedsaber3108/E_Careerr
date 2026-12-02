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

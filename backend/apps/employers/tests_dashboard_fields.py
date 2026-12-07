"""Employer dashboard fields: applicants per posting by stage, and applications in the last 7 days."""
import datetime

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.employers.models import EmployerProfile, JobApplication, JobPosting
from apps.jobs.models import Company, Job

User = get_user_model()
pytestmark = pytest.mark.django_db


def _client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def world():
    company = Company.objects.create(name="Dash Co", slug="dash-co", is_active=True)
    owner = User.objects.create_user(email="owner@dash.example", password="Pass1234!", role="employer")
    EmployerProfile.objects.create(user=owner, company=company, job_title="HR", is_verified=True)
    job = Job.objects.create(
        company=company, title="Engineer", slug="dash-eng", location="Cairo", location_type="onsite",
        industry="technology", experience_level="mid", description="d", source_url="https://dash.example/j",
        posted_at=datetime.date.today(), quality_state="active",
    )
    posting = JobPosting.objects.create(
        employer=owner.employer_profile, company=company, title="Engineer", description="d", requirements="r",
        apply_url="https://dash.example/apply", status="published", mirrored_job=job,
    )
    empty = JobPosting.objects.create(
        employer=owner.employer_profile, company=company, title="Draft", description="d", requirements="r",
        apply_url="https://dash.example/apply2", status="draft",
    )
    for i, stage in enumerate(["applied", "applied", "viewed", "shortlisted", "rejected"]):
        cand = User.objects.create_user(email=f"c{i}@dash.example", password="Pass1234!", role="jobseeker")
        app = JobApplication.objects.create(user=cand, job=job)
        JobApplication.objects.filter(pk=app.pk).update(status=stage)
    old = JobApplication.objects.order_by("pk").first()
    JobApplication.objects.filter(pk=old.pk).update(applied_at=timezone.now() - datetime.timedelta(days=10))
    return {"owner": owner, "posting": posting, "empty": empty}


def _unwrap(body):
    """The API may wrap in {success, data} and paginate in {results}."""
    for _ in range(3):
        if isinstance(body, dict) and "data" in body and "success" in body:
            body = body["data"]
        elif isinstance(body, dict) and "results" in body:
            body = body["results"]
    return body


def test_postings_carry_applicants_by_stage(world):
    rows = _unwrap(_client(world["owner"]).get("/api/v1/employer/jobs/").json())
    by_id = {r["id"]: r for r in rows}
    published = by_id[world["posting"].id]
    assert published["applications_count"] == 5
    assert published["applications_by_stage"] == {"applied": 2, "viewed": 1, "shortlisted": 1, "rejected": 1}
    draft = by_id[world["empty"].id]
    assert draft["applications_count"] == 0
    assert draft["applications_by_stage"] == {"applied": 0, "viewed": 0, "shortlisted": 0, "rejected": 0}


def test_stats_count_applications_in_the_last_7_days(world):
    body = _unwrap(_client(world["owner"]).get("/api/v1/employer/profile/stats/").json())
    assert body["applications"]["total_applications"] == 5
    assert body["applications"]["new_last_7_days"] == 4


def test_candidates_cannot_read_employer_dashboard_data(world):
    cand = User.objects.create_user(email="nosy@dash.example", password="Pass1234!", role="jobseeker")
    assert _client(cand).get("/api/v1/employer/profile/stats/").status_code == 403
    assert _client(cand).get("/api/v1/employer/jobs/").status_code == 403

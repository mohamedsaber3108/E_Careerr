"""
CAR-002: the public jobs API must not show the stale stored `status`
(often "rejected" on healthy jobs); it shows a value derived from quality_state.
"""
import pytest
from rest_framework.test import APIClient

from apps.jobs.serializers import JobDetailSerializer, JobListSerializer


@pytest.mark.django_db
def test_visible_job_with_stale_rejected_status_shows_active(job):
    job.status = "rejected"
    job.quality_state = "active"
    job.save(update_fields=["status", "quality_state"])
    assert JobListSerializer(job).data["status"] == "active"
    assert JobDetailSerializer(job).data["status"] == "active"


@pytest.mark.django_db
def test_hidden_job_shows_inactive(job):
    job.quality_state = "expired"
    job.save(update_fields=["quality_state"])
    assert JobListSerializer(job).data["status"] == "inactive"


@pytest.mark.django_db
def test_public_list_never_says_rejected(job):
    job.status = "rejected"
    job.quality_state = "active"
    job.save(update_fields=["status", "quality_state"])
    resp = APIClient().get("/api/v1/jobs/")
    assert resp.status_code == 200
    results = resp.json()["data"]["results"]
    assert results, "the visible job must be listed"
    assert {r["status"] for r in results} == {"active"}


@pytest.mark.django_db
def test_similar_jobs_use_visibility_not_stale_status(job, company, source):
    from apps.jobs.models import Job

    other = Job.objects.create(
        title="Other", slug="other", company=company, source=source, location="Remote",
        location_type="remote", industry=job.industry, experience_level="mid",
        description="d", source_url="https://testboard.example.com/jobs/2",
        posted_at=job.posted_at, status="rejected", quality_state="active",
    )
    similar = JobDetailSerializer(job).data["similar_jobs"]
    assert other.slug in [j["slug"] for j in similar]

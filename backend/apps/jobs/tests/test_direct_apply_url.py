"""O19-8.2 (owner order 019): Apply goes to the verified employer URL, never
to an unverified one, and the API says when it is not direct."""
import datetime

import pytest
from rest_framework.test import APIClient

from apps.jobs.models import Company, Job

pytestmark = pytest.mark.django_db

LISTING = "https://board.example/listing/42"
EMPLOYER = "https://acme.example/careers/42"


def _job(slug, *, verified, direct=EMPLOYER):
    company = Company.objects.create(name=f"Acme {slug}", slug=f"acme-{slug}")
    return Job.objects.create(
        company=company,
        title="Backend Engineer",
        slug=slug,
        location="Remote",
        location_type="remote",
        industry="technology",
        experience_level="senior",
        description="Test",
        source_url=LISTING,
        direct_apply_url=direct,
        apply_url_verified=verified,
        posted_at=datetime.date.today(),
        quality_state="direct_verified" if verified else "active",
    )


def _apply(slug):
    resp = APIClient().post(f"/api/v1/jobs/{slug}/apply/")
    assert resp.status_code == 200, resp.content
    return resp.json()["data"]


def test_verified_employer_url_is_where_apply_goes():
    job = _job("o19-verified", verified=True)
    assert _apply(job.slug) == {"source_url": EMPLOYER, "direct": True}


def test_unverified_employer_url_is_never_used():
    job = _job("o19-unverified", verified=False)
    data = _apply(job.slug)
    assert data["source_url"] is None
    assert data["direct"] is False


def test_verified_flag_without_a_url_gives_no_apply_link():
    job = _job("o19-empty", verified=True, direct="")
    assert job.has_verified_direct_apply is False
    data = _apply(job.slug)
    assert data == {"source_url": None, "direct": False}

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


def test_quick_apply_prepare_never_hands_out_an_unverified_url():
    from django.contrib.auth import get_user_model

    from apps.employers.quick_apply_service import quick_apply_service

    user = get_user_model().objects.create_user(email="o19-qa@example.test", password=None)
    job = _job("o19-qa-unverified", verified=False)
    result = quick_apply_service.prepare_application(user, job)
    assert result["apply_url"] is None
    assert result["apply_unavailable_reason"] == "apply_url_not_verified"


def test_quick_apply_prepare_gives_the_verified_url():
    from django.contrib.auth import get_user_model

    from apps.employers.quick_apply_service import quick_apply_service

    user = get_user_model().objects.create_user(email="o19-qa2@example.test", password=None)
    job = _job("o19-qa-verified", verified=True)
    result = quick_apply_service.prepare_application(user, job)
    assert result["apply_url"] == EMPLOYER
    assert result["apply_unavailable_reason"] is None


def test_admin_cannot_tick_the_verified_flag_by_hand():
    from django.contrib import admin

    from apps.employers.models import JobPosting

    readonly = admin.site._registry[JobPosting].readonly_fields
    assert "apply_url_verified" in readonly
    assert "apply_url_checked_at" in readonly


def test_job_json_says_when_the_apply_link_was_checked():
    from django.utils import timezone

    job = _job("o19-checked", verified=True)
    job.apply_url_checked_at = timezone.now()
    job.save(update_fields=["apply_url_checked_at"])
    body = APIClient().get(f"/api/v1/jobs/{job.slug}/").json()
    data = body.get("data", body)
    assert data["apply_url_checked_at"]


def test_job_json_hides_the_check_date_of_an_unverified_job():
    from django.utils import timezone

    job = _job("o19-checked-unverified", verified=False)
    job.apply_url_checked_at = timezone.now()
    job.save(update_fields=["apply_url_checked_at"])
    body = APIClient().get(f"/api/v1/jobs/{job.slug}/").json()
    data = body.get("data", body)
    assert data["apply_url_checked_at"] is None


def test_public_job_json_hides_an_unverified_employer_url():
    job = _job("o19-json-unverified", verified=False)
    resp = APIClient().get(f"/api/v1/jobs/{job.slug}/")
    assert resp.status_code == 200, resp.content
    body = resp.json()
    data = body.get("data", body)
    assert data["direct_apply_url"] is None
    assert data["apply_url_verified"] is False


def test_public_job_json_shows_a_verified_employer_url():
    job = _job("o19-json-verified", verified=True)
    body = APIClient().get(f"/api/v1/jobs/{job.slug}/").json()
    data = body.get("data", body)
    assert data["direct_apply_url"] == EMPLOYER


def test_search_index_never_stores_an_unverified_employer_url():
    from apps.search.document import job_to_search_document

    assert "direct_apply_url" not in job_to_search_document(_job("o19-doc-unverified", verified=False))
    assert job_to_search_document(_job("o19-doc-verified", verified=True))["direct_apply_url"] == EMPLOYER


def test_postgres_fallback_search_never_returns_an_unverified_employer_url():
    from apps.search.plugins.postgres_plugin import PostgresSearchPlugin

    plugin = PostgresSearchPlugin()
    assert plugin._job_to_dict(_job("o19-pg-unverified", verified=False))["direct_apply_url"] == ""
    assert plugin._job_to_dict(_job("o19-pg-verified", verified=True))["direct_apply_url"] == EMPLOYER

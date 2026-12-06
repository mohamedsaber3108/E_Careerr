"""Spec 06 task 1: job detail exposes the new_job_page switch (default OFF) and open roles."""
import datetime

import pytest
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag
from apps.jobs.models import Company, Job

pytestmark = pytest.mark.django_db


def _job(slug, company):
    return Job.objects.create(
        company=company, title="Backend Engineer", slug=slug, location="Remote",
        location_type="remote", industry="technology", experience_level="senior",
        description="Test", source_url="https://board.example/l/1",
        direct_apply_url="https://acme.example/careers/" + slug, apply_url_verified=True,
        posted_at=datetime.date.today(), quality_state="direct_verified",
    )


def _get(slug):
    body = APIClient().get(f"/api/v1/jobs/{slug}/").json()
    return body.get("data", body)


def test_new_job_page_defaults_off_without_a_flag_row():
    company = Company.objects.create(name="Acme", slug="acme-v2")
    _job("v2-a", company)
    body = _get("v2-a")
    assert body["new_job_page"] is False


def test_new_job_page_follows_the_flag_and_counts_open_roles():
    company = Company.objects.create(name="Acme", slug="acme-v2b")
    _job("v2-b1", company)
    _job("v2-b2", company)
    FeatureFlag.objects.update_or_create(key="new_job_page", defaults={"label": "New job page", "is_enabled": True})
    body = _get("v2-b1")
    assert body["new_job_page"] is True
    assert body["company_open_roles"] == 2
    FeatureFlag.objects.filter(key="new_job_page").update(is_enabled=False)
    from apps.core.flags import clear_cache
    clear_cache("new_job_page")
    assert _get("v2-b1")["new_job_page"] is False

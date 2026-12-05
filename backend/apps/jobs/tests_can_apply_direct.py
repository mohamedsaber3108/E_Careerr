"""Spec 02 task 2: can_apply_direct is the one server-side Apply gate."""
import datetime

import pytest
from rest_framework.test import APIClient

from apps.jobs.models import Company, Job
from apps.verification import models as vmodels
from apps.verification.models import BlockedDomain

pytestmark = pytest.mark.django_db

EMPLOYER = "https://acme.example/careers/42"


@pytest.fixture(autouse=True)
def _fresh_blocked_cache():
    vmodels._blocked_cache = None
    yield
    vmodels._blocked_cache = None


def _job(slug, *, url=EMPLOYER, verified=True, **extra):
    company = Company.objects.create(name=f"Acme {slug}", slug=f"acme-{slug}")
    fields = dict(
        company=company, title="Backend Engineer", slug=slug, location="Remote",
        location_type="remote", industry="technology", experience_level="senior",
        description="Test", source_url="https://board.example/l/1",
        direct_apply_url=url, apply_url_verified=verified,
        posted_at=datetime.date.today(), quality_state="direct_verified",
    )
    fields.update(extra)
    return Job.objects.create(**fields)


def test_verified_direct_url_can_apply():
    assert _job("cad-ok").can_apply_direct is True


@pytest.mark.parametrize("kwargs", [
    {"url": ""},
    {"verified": False},
    {"is_expired": True},
    {"quality_state": "expired"},
    {"deadline": datetime.date.today() - datetime.timedelta(days=2)},
])
def test_gate_closes(kwargs):
    assert _job("cad-closed", **kwargs).can_apply_direct is False


def test_blocked_host_cannot_apply():
    BlockedDomain.objects.update_or_create(domain="indeed.com", defaults={"is_active": True})
    assert _job("cad-blocked", url="https://apply.indeed.com/job/1").can_apply_direct is False
    assert _job("cad-notblocked", url="https://notindeed.com/job/1").can_apply_direct is True


def test_field_in_list_and_detail_api():
    ok = _job("cad-api-ok")
    bad = _job("cad-api-bad", verified=False)
    client = APIClient()
    detail = client.get(f"/api/v1/jobs/{ok.slug}/").json()
    assert detail.get("data", detail)["can_apply_direct"] is True
    detail = client.get(f"/api/v1/jobs/{bad.slug}/").json()
    assert detail.get("data", detail)["can_apply_direct"] is False
    body = client.get("/api/v1/jobs/").json()
    rows = body.get("data", body)
    rows = rows.get("results", rows) if isinstance(rows, dict) else rows
    by_slug = {r["slug"]: r for r in rows}
    assert by_slug[ok.slug]["can_apply_direct"] is True
    assert by_slug[bad.slug]["can_apply_direct"] is False

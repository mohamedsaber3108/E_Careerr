"""Jobs list filters for the owner's regions: country, direct_only (the Apply gate), posted_within, seniority."""
import datetime

import pytest
from rest_framework.test import APIClient

from apps.jobs.models import Company, Job
from apps.verification import models as vmodels

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _fresh_blocklist():
    vmodels._blocked_cache, vmodels._blocked_cache_ts = None, 0
    yield
    vmodels._blocked_cache, vmodels._blocked_cache_ts = None, 0


def _job(slug, **kw):
    company, _ = Company.objects.get_or_create(name="Acme", slug="acme-lf")
    data = dict(
        company=company, title="Engineer", slug=slug, location="Cairo, Egypt", location_type="onsite",
        industry="technology", experience_level="mid", description="d", source_url="https://board.example/" + slug,
        direct_apply_url="https://acme.example/careers/" + slug, apply_url_verified=True,
        posted_at=datetime.date.today(), quality_state="direct_verified",
    )
    data.update(kw)
    return Job.objects.create(**data)


def _slugs(query):
    body = APIClient().get("/api/v1/jobs/" + query).json()
    data = body.get("data", body)
    rows = data.get("results", data) if isinstance(data, dict) else data
    if isinstance(body, dict) and "results" in body:
        rows = body["results"]
    return sorted(r["slug"] for r in rows)


def test_country_matches_english_and_arabic_names_and_cities():
    _job("lf-cairo", location="Cairo, Egypt")
    _job("lf-ar", location="القاهرة")
    _job("lf-riyadh", location="Riyadh")
    _job("lf-dubai", location="Dubai, UAE")
    assert _slugs("?country=EG") == ["lf-ar", "lf-cairo"]
    assert _slugs("?country=sa") == ["lf-riyadh"]
    assert _slugs("?country=AE") == ["lf-dubai"]
    assert len(_slugs("?country=XX")) == 4  # unknown code: no filter


def test_direct_only_uses_the_apply_gate():
    _job("lf-ok")
    _job("lf-unverified", apply_url_verified=False)
    _job("lf-nourl", direct_apply_url="")
    _job("lf-needs", quality_state="needs_verification")
    _job("lf-past", deadline=datetime.date.today() - datetime.timedelta(days=1))
    _job("lf-board", direct_apply_url="https://eg.indeed.com/viewjob?jk=1")
    vmodels.BlockedDomain.objects.update_or_create(domain="indeed.com", defaults={"is_active": True})
    only = _slugs("?direct_only=true")
    assert only == ["lf-ok"]
    for job in Job.objects.filter(slug__in=only):
        assert job.can_apply_direct is True
    # every job the gate refuses is left out by the filter too
    refused = [j.slug for j in Job.objects.all() if not j.can_apply_direct]
    assert not set(refused) & set(only)
    assert len(_slugs("?direct_only=false")) >= 5


def test_posted_within_and_seniority():
    _job("lf-new", experience_level="senior")
    _job("lf-old", posted_at=datetime.date.today() - datetime.timedelta(days=10))
    assert _slugs("?posted_within=7") == ["lf-new"]
    assert sorted(_slugs("?posted_within=30")) == ["lf-new", "lf-old"]
    assert _slugs("?seniority=senior") == ["lf-new"]


def test_company_detail_carries_size_and_verified_badge():
    Company.objects.create(name="Verified Co", slug="ver-co", size="51-200", is_verified=True)
    body = APIClient().get("/api/v1/jobs/companies/ver-co/").json()
    data = body.get("data", body)
    assert data["size"] == "51-200" and data["is_verified"] is True

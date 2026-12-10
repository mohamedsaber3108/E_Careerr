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


def test_city_filter_allowlist_and_bad_values_ignored():
    _job("lf-cairo", location="New Cairo, Egypt")
    _job("lf-ar", location="القاهرة")
    _job("lf-dubai", location="Dubai, UAE")
    assert _slugs("?city=cairo") == ["lf-ar", "lf-cairo"]
    assert _slugs("?city=Dubai") == ["lf-dubai"]
    assert len(_slugs("?city=atlantis")) == 3
    assert len(_slugs("?city=%27%3B--")) == 3
    # city and the direct-apply rule combine: an unverified Cairo job stays hidden
    _job("lf-hidden", location="Cairo", apply_url_verified=False)
    assert "lf-hidden" not in _slugs("?city=cairo&direct_only=true")


def test_mena_remote_needs_remote_and_a_mena_place():
    _job("lf-r-eg", location="Remote - Egypt", location_type="remote")
    _job("lf-r-mena", location="Remote (MENA)", location_type="remote")
    _job("lf-r-us", location="Remote - United States", location_type="remote")
    _job("lf-r-plain", location="Remote", location_type="remote")
    _job("lf-onsite", location="Cairo, Egypt", location_type="onsite")
    assert _slugs("?mena_remote=true") == ["lf-r-eg", "lf-r-mena"]
    assert len(_slugs("?mena_remote=false")) == 5
    assert len(_slugs("?mena_remote=banana")) == 5  # not a boolean: no filter


def test_location_terms_match_whole_words_only():
    _job("lf-romania", location="Remote - Romania", location_type="remote")
    _job("lf-woman", location="Remote - Women in Tech", location_type="remote")
    _job("lf-philomena", location="Remote - Philomena Labs", location_type="remote")
    _job("lf-oman", location="Remote - Oman", location_type="remote")
    _job("lf-oman-ar", location="عن بعد - سلطنة عمان", location_type="remote")
    _job("lf-amman-ar", location="عمان، الأردن", location_type="remote")
    _job("lf-amman", location="Amman", location_type="onsite")
    assert _slugs("?mena_remote=true") == ["lf-amman-ar", "lf-oman", "lf-oman-ar"]
    assert _slugs("?country=OM") == ["lf-oman", "lf-oman-ar"]
    assert _slugs("?country=JO") == ["lf-amman", "lf-amman-ar"]
    assert _slugs("?city=amman") == ["lf-amman", "lf-amman-ar"]


def test_source_filter_only_for_active_sources():
    from apps.jobs.models import Source

    live = Source.objects.create(name="Live", slug="live-src", url="https://live.example", is_active=True)
    off = Source.objects.create(name="Off", slug="off-src", url="https://off.example", is_active=False)
    _job("lf-a", source=live)
    _job("lf-b", source=off)
    _job("lf-c")
    assert _slugs("?source=live-src") == ["lf-a"]
    assert len(_slugs("?source=off-src")) == 3  # inactive source: ignored
    assert len(_slugs("?source=nope")) == 3


def test_company_detail_carries_size_and_verified_badge():
    Company.objects.create(name="Verified Co", slug="ver-co", size="51-200", is_verified=True)
    body = APIClient().get("/api/v1/jobs/companies/ver-co/").json()
    data = body.get("data", body)
    assert data["size"] == "51-200" and data["is_verified"] is True

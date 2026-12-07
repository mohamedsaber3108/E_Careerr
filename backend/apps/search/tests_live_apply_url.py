"""Search results take the Apply URL from the database, not from the indexed copy, which can be stale."""
import datetime
from unittest.mock import patch

import pytest
from rest_framework.test import APIClient

from apps.jobs.models import Company, Job
from apps.search.plugins.base import SearchResponse, SearchResult

pytestmark = pytest.mark.django_db
URL = "https://boards.greenhouse.io/acme/jobs/1"


def _job(slug, **extra):
    company = Company.objects.create(name=f"Co {slug}", slug=f"co-{slug}")
    fields = dict(
        company=company, title="Backend Engineer", slug=slug, location="Remote", location_type="remote",
        industry="technology", experience_level="mid", description="d", source_url="https://board.example/" + slug,
        direct_apply_url=URL, apply_url_verified=True, posted_at=datetime.date.today(), quality_state="direct_verified",
    )
    fields.update(extra)
    return Job.objects.create(**fields)


def _search(*jobs):
    # the index copy still carries the employer URL for every job
    hits = [SearchResult(id=str(j.pk), score=1.0, data={"slug": j.slug, "direct_apply_url": URL}) for j in jobs]
    resp = SearchResponse(hits=hits, total=len(hits), page=1, per_page=20)
    with patch("apps.search.views.search_service.search_jobs", return_value=resp):
        r = APIClient().get("/api/v1/search/jobs/", {"q": "x"})
    assert r.status_code == 200, r.content
    return {h["slug"]: h["direct_apply_url"] for h in r.json()["data"]["hits"]}


def test_open_verified_job_keeps_its_url():
    ok = _job("live-ok")
    assert _search(ok) == {"live-ok": URL}


def test_job_that_expired_or_lost_verification_after_indexing_has_no_url():
    expired = _job("live-expired", is_expired=True)
    unverified = _job("live-unverified", apply_url_verified=False)
    demoted = _job("live-demoted", quality_state="needs_verification")
    ok = _job("live-ok2")
    assert _search(expired, unverified, demoted, ok) == {
        "live-expired": "", "live-unverified": "", "live-demoted": "", "live-ok2": URL}


def test_deleted_job_has_no_url():
    gone = _job("live-gone")
    hit = SearchResult(id=str(gone.pk), score=1.0, data={"slug": "live-gone", "direct_apply_url": URL})
    gone.delete()
    resp = SearchResponse(hits=[hit], total=1, page=1, per_page=20)
    with patch("apps.search.views.search_service.search_jobs", return_value=resp):
        r = APIClient().get("/api/v1/search/jobs/", {"q": "x"})
    assert r.json()["data"]["hits"][0]["direct_apply_url"] == ""

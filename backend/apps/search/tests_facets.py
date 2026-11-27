"""
F8: /api/v1/search/facets/ called SearchService.get_facets, which did not exist,
so the route always failed. It now returns facet counts from real jobs, with
the mandatory trust filter applied.
"""
import datetime

import pytest
from rest_framework.test import APIClient

from apps.search.services import search_service


def _job(company, source, slug, level, location, trust):
    from apps.jobs.models import Job

    return Job.objects.create(
        title=f"Job {slug}", slug=slug, company=company, source=source,
        location=location, location_type="remote", industry="technology",
        experience_level=level, description="d",
        source_url=f"https://testboard.example.com/jobs/{slug}",
        posted_at=datetime.date.today(), status="active", legitimacy_score=trust,
    )


@pytest.fixture
def jobs(db, company, source):
    _job(company, source, "a", "mid", "Cairo", 0.9)
    _job(company, source, "b", "senior", "Riyadh", 0.9)
    _job(company, source, "low", "entry", "Cairo", 0.1)  # below the trust floor


def _counts(data, field):
    return {item["value"]: item["count"] for item in data.get(field, [])}


@pytest.mark.django_db
def test_counts_visible_jobs_and_skip_low_trust(jobs):
    data = search_service.get_facets(facet_fields=["experience_level"])
    assert _counts(data, "experience_level") == {"mid": 1, "senior": 1}


@pytest.mark.django_db
def test_items_have_value_and_count(jobs):
    data = search_service.get_facets()
    assert data, "default facets returned nothing"
    for items in data.values():
        for item in items:
            assert set(item) == {"value", "count"}


@pytest.mark.django_db
def test_location_filter_narrows_counts(jobs):
    data = search_service.get_facets(filters={"location": "Cairo"}, facet_fields=["experience_level"])
    assert _counts(data, "experience_level") == {"mid": 1}


@pytest.mark.django_db
def test_facets_route_answers(jobs):
    resp = APIClient().get("/api/v1/search/facets/", {"facets": "experience_level"})
    assert resp.status_code == 200, resp.content[:300]
    body = resp.json()
    assert body["success"] is True
    assert _counts(body["data"], "experience_level") == {"mid": 1, "senior": 1}

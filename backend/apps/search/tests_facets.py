"""
F8: /api/v1/search/facets/ called SearchService.get_facets, which did not exist,
so the route always failed. It now returns facet counts from real jobs.
"""
import pytest
from rest_framework.test import APIClient

from apps.search.services import search_service


def test_service_has_get_facets():
    assert callable(getattr(search_service, "get_facets", None))


@pytest.mark.django_db
def test_facets_route_answers(job):
    resp = APIClient().get("/api/v1/search/facets/", {"facets": "location_type,experience_level"})
    assert resp.status_code == 200, resp.content[:300]
    body = resp.json()
    assert body["success"] is True
    assert set(body["data"]).issubset({"location_type", "experience_level"})

"""Occupation and career path routes take the public uuid; they answered 500 for every real uuid."""
import pytest
from rest_framework.test import APIClient

from apps.skills.models import CareerPath, Occupation


@pytest.fixture
def paths(db):
    a = Occupation.objects.create(esco_uri="http://example.test/occ/a", name="A")
    b = Occupation.objects.create(esco_uri="http://example.test/occ/b", name="B")
    return a, b, CareerPath.objects.create(from_occupation=a, to_occupation=b)


@pytest.mark.django_db
def test_occupation_and_career_path_routes_find_the_row_by_uuid(paths):
    a, _b, cp = paths
    c = APIClient()
    for url in (
        f"/api/v1/skills/occupations/{a.uuid}/",
        f"/api/v1/skills/occupations/{a.uuid}/skills/",
        f"/api/v1/skills/occupations/{a.uuid}/career-paths/",
        f"/api/v1/skills/career-paths/{cp.uuid}/",
    ):
        assert c.get(url).status_code == 200, url


@pytest.mark.django_db
def test_unknown_uuid_is_404_not_500(db):
    c = APIClient()
    for url in (
        "/api/v1/skills/occupations/6f1c1f0e-0000-4000-8000-000000000001/",
        "/api/v1/skills/occupations/6f1c1f0e-0000-4000-8000-000000000001/skills/",
        "/api/v1/skills/occupations/6f1c1f0e-0000-4000-8000-000000000001/career-paths/",
        "/api/v1/skills/career-paths/6f1c1f0e-0000-4000-8000-000000000001/",
    ):
        assert c.get(url).status_code == 404, url

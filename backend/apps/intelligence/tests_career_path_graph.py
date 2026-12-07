"""The career path graph imported a CareerPath model from the wrong app (ImportError, 500 on every call)."""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.intelligence.knowledge_graph import KnowledgeGraphService
from apps.skills.models import CareerPath, Occupation

User = get_user_model()


@pytest.mark.django_db
def test_paths_graph_lists_the_next_roles():
    a = Occupation.objects.create(esco_uri="http://example.test/occ/dev", name="Developer")
    b = Occupation.objects.create(esco_uri="http://example.test/occ/lead", name="Tech Lead")
    CareerPath.objects.create(from_occupation=a, to_occupation=b)
    result = KnowledgeGraphService().get_career_path_graph("Developer")
    assert result.paths == [["Developer", "Tech Lead"]]


@pytest.mark.django_db
def test_paths_endpoint_does_not_500():
    c = APIClient()
    c.force_authenticate(User.objects.create_user(email="graph-p@example.test", password=None, role="jobseeker"))
    assert c.get("/api/v1/intelligence/graph/role/Developer/paths/").status_code < 500

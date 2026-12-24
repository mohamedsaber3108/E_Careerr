"""Patch 02: a badge comes only from a passed attempt."""
import pytest
from rest_framework.test import APIClient


@pytest.mark.django_db
def test_nobody_gives_themselves_a_badge(django_user_model):
    client = APIClient()
    client.force_authenticate(django_user_model.objects.create_user(email="bd@example.test", password=None, role="jobseeker"))
    assert client.post("/api/v1/assessment/badges/create/", {"skill_name": "Python", "score": 100}, format="json").status_code == 403

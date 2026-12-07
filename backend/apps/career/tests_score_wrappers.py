"""score-trends wrapped a function view and passed it a DRF Request (500)."""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

User = get_user_model()


def _client():
    c = APIClient()
    c.force_authenticate(User.objects.create_user(email="score-w@example.test", password=None, role="jobseeker"))
    return c


@pytest.mark.django_db
def test_score_trends_view_does_not_500():
    assert _client().get("/api/v1/career/score-trends/").status_code < 500


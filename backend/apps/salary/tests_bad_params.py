"""Missing or invalid query parameters are a 400; the blanket except turned them into a 500."""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

User = get_user_model()


def _client():
    c = APIClient()
    c.force_authenticate(User.objects.create_user(email="salary-p@example.test", password=None, role="jobseeker"))
    return c


@pytest.mark.django_db
def test_benchmark_without_required_params_is_400():
    assert _client().get("/api/v1/salary/benchmark/").status_code == 400


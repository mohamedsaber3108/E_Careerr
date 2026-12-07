"""A goal or action id that is not a number was a ValueError inside the lookup (500); it is a 404."""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

User = get_user_model()


@pytest.mark.django_db
@pytest.mark.parametrize("path", [
    "goals/x/",
    "goals/x/actions/",
    "goals/x/actions/x/",
])
def test_non_numeric_goal_ids_are_404(path):
    c = APIClient()
    c.force_authenticate(User.objects.create_user(email="goal-bad@example.test", password=None, role="jobseeker"))
    assert c.get(f"/api/v1/career/{path}").status_code == 404, path

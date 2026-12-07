"""The match explanation route takes the job uuid; it answered 500 for every real uuid."""
import uuid

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from tests.factories import JobFactory

User = get_user_model()


def _seeker_client():
    c = APIClient()
    c.force_authenticate(User.objects.create_user(email="me-seeker@example.test", password=None, role="jobseeker"))
    return c


@pytest.mark.django_db
def test_match_explanation_finds_the_job_by_uuid():
    job = JobFactory()
    assert _seeker_client().get(f"/api/v1/jobs/{job.uuid}/match-explanation/").status_code == 200


@pytest.mark.django_db
def test_match_explanation_unknown_job_is_404():
    assert _seeker_client().get(f"/api/v1/jobs/{uuid.uuid4()}/match-explanation/").status_code == 404

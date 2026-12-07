"""The notification detail route takes the public uuid; it answered 500 for every real uuid."""
import uuid

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.notifications.models import UserNotification

User = get_user_model()


def _client(email):
    user = User.objects.create_user(email=email, password=None, role="jobseeker")
    c = APIClient()
    c.force_authenticate(user)
    return user, c


@pytest.mark.django_db
def test_owner_reads_a_notification_by_uuid_and_another_user_gets_404():
    owner, c = _client("n-owner@example.test")
    _other, other_client = _client("n-other@example.test")
    n = UserNotification.objects.create(user=owner, title="t", message="m")
    url = f"/api/v1/notifications/notifications/{n.uuid}/"
    assert c.get(url).status_code == 200
    assert other_client.get(url).status_code == 404


@pytest.mark.django_db
def test_unknown_uuid_is_404():
    _u, c = _client("n-unknown@example.test")
    assert c.get(f"/api/v1/notifications/notifications/{uuid.uuid4()}/").status_code == 404

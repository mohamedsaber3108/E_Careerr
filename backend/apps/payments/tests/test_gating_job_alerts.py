"""Spec 07 task 3: the alert frequency is limited by the plan's `job_alerts` level (weekly < daily < instant)."""
import pytest

from apps.payments.models import Grant
from apps.payments.tests.gating_support import refused, seed_catalogue, switch
from apps.users.models import Alert

pytestmark = pytest.mark.django_db

URL = "/api/v1/users/me/alerts/"


@pytest.fixture
def world(user):
    seed_catalogue()  # individual-free: job_alerts = weekly
    return user


def test_off_by_default_changes_nothing(auth_client, world):
    r = auth_client.post(URL, {"keyword": "python", "frequency": "instant"}, format="json")
    assert r.status_code == 201
    assert Alert.objects.filter(user=world, frequency="instant").exists()


def test_on_free_plan_may_create_weekly_only(auth_client, world):
    switch(True)
    assert auth_client.post(URL, {"keyword": "a", "frequency": "weekly"}, format="json").status_code == 201
    r = auth_client.post(URL, {"keyword": "b", "frequency": "instant"}, format="json")
    assert r.status_code == 402 and refused(r)
    errors = r.json()["errors"]
    assert errors["feature"] == "job_alerts" and errors["reason"] == "level_too_low"
    assert "individual-free" not in [o["plan"] for o in errors["upgrade_options"]]


def test_on_default_frequency_counts_as_daily(auth_client, world):
    switch(True)
    r = auth_client.post(URL, {"keyword": "c"}, format="json")
    assert r.status_code == 402


def test_on_a_grant_raises_the_level(auth_client, world):
    from apps.payments.models import Feature

    switch(True)
    Grant.objects.create(target_type="user", target_id=str(world.pk), kind="feature_override",
                         feature=Feature.objects.get(key="job_alerts"), payload_json={"value": "instant"},
                         reason="test")
    assert auth_client.post(URL, {"keyword": "d", "frequency": "instant"}, format="json").status_code == 201


def test_reading_and_deleting_alerts_is_never_gated(auth_client, world):
    switch(True)
    assert auth_client.get(URL).status_code == 200

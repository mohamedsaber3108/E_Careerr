"""Spec 07 task 3: starting an assessment uses the monthly `assessments` allowance."""
import pytest

from apps.payments.tests.gating_support import exhaust, refused, seed_catalogue, switch, used

pytestmark = pytest.mark.django_db

START = "/api/v1/assessment/assessments/start/"


@pytest.fixture
def world(user):
    seed_catalogue()
    return user


def test_off_by_default_changes_nothing(auth_client, world):
    before = exhaust(world, "assessments")
    assert not refused(auth_client.post(START, {}, format="json"))
    assert used(world, "assessments") == before


def test_on_refuses_when_used_up_with_upgrade_body(auth_client, world):
    switch(True)
    exhaust(world, "assessments")
    r = auth_client.post(START, {}, format="json")
    assert r.status_code == 402
    assert r.json()["errors"]["feature"] == "assessments" and "upgrade_options" in r.json()["errors"]


def test_on_a_start_that_fails_costs_nothing(auth_client, world):
    """Here the start fails (no assessment is set up), so the unit taken by the permission is given back.
    Counting on a successful request is covered in test_quotas_enforced.py."""
    switch(True)
    r = auth_client.post(START, {}, format="json")
    assert r.status_code >= 400 and not refused(r)
    assert used(world, "assessments") == 0

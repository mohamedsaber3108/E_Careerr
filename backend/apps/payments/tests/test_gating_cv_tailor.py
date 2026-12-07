"""Spec 07 task 3: CV tailoring uses the `cv_tailor` allowance and costs AI credits."""
import uuid

import pytest
from django.urls import reverse

from apps.payments.tests.gating_support import exhaust, refused, seed_catalogue, switch, used

pytestmark = pytest.mark.django_db

ROUTES = [("career:cv-tailor", "post"), ("career:job-tailor", "post")]  # cover letters have their own allowance (test_metered_endpoints.py)


@pytest.fixture
def world(user):
    seed_catalogue()
    return user


def _call(client, name):
    return client.post(reverse(name, args=[uuid.uuid4()]), {}, format="json")


@pytest.mark.parametrize("name,_m", ROUTES)
def test_off_by_default_changes_nothing(auth_client, world, name, _m):
    before = exhaust(world, "cv_tailor")
    assert not refused(_call(auth_client, name))
    assert used(world, "cv_tailor") == before and used(world, "ai_credits") == 0


@pytest.mark.parametrize("name,_m", ROUTES)
def test_on_refuses_when_tailor_allowance_is_used_up(auth_client, world, name, _m):
    switch(True)
    exhaust(world, "cv_tailor")
    r = _call(auth_client, name)
    assert r.status_code == 402
    assert r.json()["errors"]["feature"] == "cv_tailor"
    assert used(world, "ai_credits") == 0  # a refusal costs nothing


def test_on_a_failed_tailor_costs_nothing_and_leaves_ai_credits_to_the_gateway(auth_client, world):
    switch(True)
    r = _call(auth_client, "career:cv-tailor")  # a made-up job: the view fails, so the unit is given back
    assert r.status_code >= 400 and not refused(r)
    assert used(world, "cv_tailor") == 0
    assert used(world, "ai_credits") == 0  # checked at weight 5 here; charged by the AI gateway


def test_out_of_ai_credits_refuses_without_counting_the_tailor(auth_client, world):
    switch(True)
    exhaust(world, "ai_credits")
    r = _call(auth_client, "career:cover-letter-generate")
    assert r.status_code == 402 and r.json()["errors"]["feature"] == "ai_credits"
    assert used(world, "cv_tailor") == 0

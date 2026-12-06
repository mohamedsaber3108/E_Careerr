"""Spec 07 task 3: the talent score number stays `basic`; dimension breakdowns need `full`."""
import pytest

from apps.payments.models import Plan, Subscription
from apps.payments.tests.gating_support import refused, seed_catalogue, switch

pytestmark = pytest.mark.django_db

FULL_ONLY = [
    "/api/v1/career/talent-score/breakdown/",
    "/api/v1/career/score-breakdown/",
    "/api/v1/career/scores/breakdown/skills/",
    "/api/v1/career/scores/with-actions/",
]
BASIC = ["/api/v1/career/talent-score/", "/api/v1/career/talent-score/detail/", "/api/v1/career/scores/"]


@pytest.fixture
def world(user):
    seed_catalogue()  # individual-free: talent_score = basic
    return user


@pytest.mark.parametrize("url", FULL_ONLY + BASIC)
def test_off_by_default_changes_nothing(auth_client, world, url):
    assert not refused(auth_client.get(url))


@pytest.mark.parametrize("url", FULL_ONLY)
def test_on_basic_plan_is_refused(auth_client, world, url):
    switch(True)
    r = auth_client.get(url)
    assert r.status_code == 402 and r.json()["errors"]["feature"] == "talent_score"


@pytest.mark.parametrize("url", BASIC)
def test_on_basic_routes_stay_open(auth_client, world, url):
    switch(True)
    assert not refused(auth_client.get(url))


@pytest.mark.parametrize("url", FULL_ONLY)
def test_on_pro_plan_passes(auth_client, world, url):
    switch(True)
    Subscription.objects.create(subject_type="user", subject_id=str(world.pk),
                                plan=Plan.objects.get(slug="individual-pro"), status="active")
    assert not refused(auth_client.get(url))

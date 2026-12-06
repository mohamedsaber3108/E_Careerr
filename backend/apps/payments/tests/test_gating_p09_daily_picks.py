"""P09: daily picks gate. Inert while entitlements_enforced is OFF."""
import pytest

from apps.core.models import FeatureFlag
from apps.payments.models import PlanFeature
from apps.payments.tests.gating_support import refused, seed_catalogue, switch

pytestmark = pytest.mark.django_db

URL = "/api/v1/career/recommendations/"


@pytest.fixture
def world(user):
    seed_catalogue()
    # core 0019 seeds the daily_picks switch OFF (the picks job); this file tests the plan gate behind it.
    FeatureFlag.objects.filter(key="daily_picks").update(is_enabled=True)
    return user


def test_off_by_default_changes_nothing(auth_client, world):
    PlanFeature.objects.filter(feature__key="daily_picks").delete()  # a plan with no value at all
    assert not refused(auth_client.get(URL))


def test_on_plan_without_the_feature_is_refused(auth_client, world):
    switch(True)
    PlanFeature.objects.filter(feature__key="daily_picks").delete()
    r = auth_client.get(URL)
    assert r.status_code == 402
    assert r.json()["errors"]["feature"] == "daily_picks"


def test_on_plan_with_the_feature_passes(auth_client, world):
    switch(True)
    PlanFeature.objects.filter(plan__slug="individual-free", feature__key="daily_picks").update(value_json=True)
    assert not refused(auth_client.get(URL))

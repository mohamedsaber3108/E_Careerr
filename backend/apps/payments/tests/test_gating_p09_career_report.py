"""P09: career report gate. Inert while entitlements_enforced is OFF."""
import pytest
from apps.core.models import FeatureFlag
from apps.career import onboarding_service

from apps.payments.models import PlanFeature
from apps.payments.tests.gating_support import refused, seed_catalogue, switch

pytestmark = pytest.mark.django_db

URL = "/api/v1/career/onboarding/report/"


@pytest.fixture
def world(user):
    seed_catalogue()
    FeatureFlag.objects.update_or_create(key=onboarding_service.WIZARD_FLAG, defaults={"label": "x", "is_enabled": True})
    return user


def test_off_by_default_changes_nothing(auth_client, world):
    PlanFeature.objects.filter(feature__key="career_report").delete()  # a plan with no value at all
    assert not refused(auth_client.get(URL))


def test_on_plan_without_the_feature_is_refused(auth_client, world):
    switch(True)
    PlanFeature.objects.filter(feature__key="career_report").delete()
    r = auth_client.get(URL)
    assert r.status_code == 402
    assert r.json()["errors"]["feature"] == "career_report"


def test_on_plan_with_the_feature_passes(auth_client, world):
    switch(True)
    assert not refused(auth_client.get(URL))

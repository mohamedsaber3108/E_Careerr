"""P09: match_explanation gate. Inert while entitlements_enforced is OFF."""
import uuid

import pytest

from apps.payments.models import PlanFeature
from apps.payments.tests.gating_support import refused, seed_catalogue, switch

pytestmark = pytest.mark.django_db


@pytest.fixture
def url(user):
    seed_catalogue()  # individual-free: match_explanation = false
    return f"/api/v1/jobs/{uuid.uuid4()}/match-explanation/"


def test_off_by_default_changes_nothing(auth_client, url):
    assert not refused(auth_client.get(url))


def test_on_free_plan_is_refused(auth_client, url):
    switch(True)
    r = auth_client.get(url)
    assert r.status_code == 402
    assert r.json()["errors"]["feature"] == "match_explanation"


def test_on_plan_with_the_feature_passes(auth_client, url):
    switch(True)
    PlanFeature.objects.filter(plan__slug="individual-free", feature__key="match_explanation").update(value_json=True)
    assert not refused(auth_client.get(url))

"""P09: cv_profiles standing cap on stored CVs. Inert while entitlements_enforced is OFF."""
import pytest

from apps.payments.models import PlanFeature
from apps.payments.tests.gating_support import refused, seed_catalogue, switch
from apps.resume.models import Resume

pytestmark = pytest.mark.django_db

URL = "/api/v1/resume/resumes/"


@pytest.fixture
def world(user):
    seed_catalogue()  # individual-free: cv_profiles = 1
    return user


def _full(user):
    Resume.objects.create(user=user, title="CV 1")


def test_off_by_default_changes_nothing(auth_client, world):
    _full(world)
    assert not refused(auth_client.post(URL, {"title": "CV 2"}, format="json"))


def test_on_at_the_cap_is_refused(auth_client, world):
    switch(True)
    _full(world)
    r = auth_client.post(URL, {"title": "CV 2"}, format="json")
    assert r.status_code == 402
    assert r.json()["errors"]["feature"] == "cv_profiles" and r.json()["errors"]["limit"] == 1


def test_on_under_the_cap_passes(auth_client, world):
    switch(True)
    assert not refused(auth_client.post(URL, {"title": "CV 1"}, format="json"))


def test_on_raised_cap_passes(auth_client, world):
    switch(True)
    _full(world)
    PlanFeature.objects.filter(plan__slug="individual-free", feature__key="cv_profiles").update(value_json=5)
    assert not refused(auth_client.post(URL, {"title": "CV 2"}, format="json"))

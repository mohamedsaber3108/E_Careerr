"""Judge fix (PR 80 security 7): payments are OFF unless PAYMENTS_ENABLED AND the `checkout` switch are on."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag

User = get_user_model()
URL = "/api/v1/payments/checkout/"


def _client():
    c = APIClient()
    c.force_authenticate(User.objects.create_user(email="co-off@example.test", password=None, role="jobseeker"))
    return c


@pytest.mark.django_db
def test_checkout_is_refused_when_payments_are_off(settings):
    settings.PAYMENTS_ENABLED = False
    r = _client().post(URL, {"package": "x"}, format="json")
    assert r.status_code == 503  # P09: a clear "unavailable", never a success and never a plain 403
    assert r.json()["errors"]["code"] == "payments_disabled"


@pytest.mark.django_db
def test_checkout_is_refused_when_the_switch_is_off_even_if_payments_are_on(settings):
    settings.PAYMENTS_ENABLED = True
    FeatureFlag.objects.filter(key="checkout").update(is_enabled=False)
    cache.clear()
    r = _client().post(URL, {"package": "x"}, format="json")
    assert r.status_code == 403
    assert r.json()["errors"]["code"] == "feature_disabled"


@pytest.mark.django_db
def test_a_deleted_checkout_row_means_off_not_on(settings):
    settings.PAYMENTS_ENABLED = True
    FeatureFlag.objects.filter(key="checkout").delete()
    cache.clear()
    r = _client().post(URL, {"package": "x"}, format="json")
    assert r.status_code == 403 and r.json()["errors"]["code"] == "feature_disabled"


@pytest.mark.django_db
def test_the_seeded_checkout_switch_starts_off(db):
    # The migration seeds checkout OFF. (The payments conftest turns it on for the other tests, so rebuild the seed.)
    import importlib

    FeatureFlag.objects.filter(key="checkout").delete()
    mig = importlib.import_module("apps.core.migrations.0012_seed_core_feature_flags")
    from django.apps import apps

    class _Schema:  # RunPython passes (apps, schema_editor); only apps is used
        pass

    mig.seed(apps, _Schema())
    assert FeatureFlag.objects.get(key="checkout").is_enabled is False
    assert FeatureFlag.objects.get(key="rashid").is_enabled is True


@pytest.mark.django_db
def test_mpgs_session_follows_the_same_switch(settings):
    settings.PAYMENTS_ENABLED = True
    FeatureFlag.objects.filter(key="checkout").update(is_enabled=False)
    cache.clear()
    r = _client().post("/api/v1/payments/mpgs/session/", {}, format="json")
    assert r.status_code == 403 and r.json()["errors"]["code"] == "feature_disabled"

"""P09: the browser-e2e test gateway switch cannot be used with DEBUG off, and the e2e seed refuses to run then.

config/settings/e2e.py sets PAYMENTS_E2E_GATEWAY so the web app's generic "stripe" checkout lands on the DEBUG-only
test double. These tests prove production behaviour is unchanged.
"""
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.core.models import FeatureFlag
from apps.payments.models import Package, Plan
from apps.payments.providers import AlexBankMockProvider, get_provider
from apps.payments.providers.base import ProviderError
from apps.payments.providers.stripe_provider import StripeProvider

pytestmark = pytest.mark.django_db


def test_switch_is_ignored_when_debug_is_off(settings):
    settings.DEBUG = False
    settings.PAYMENTS_E2E_GATEWAY = "alexbank_mock"
    assert isinstance(get_provider("stripe"), StripeProvider)
    with pytest.raises(ProviderError):  # the test double itself cannot be selected either
        get_provider("alexbank_mock")


def test_switch_routes_stripe_to_the_double_only_with_debug_on(settings):
    settings.DEBUG = True
    settings.PAYMENTS_E2E_GATEWAY = "alexbank_mock"
    assert isinstance(get_provider("stripe"), AlexBankMockProvider)
    settings.PAYMENTS_E2E_GATEWAY = ""
    assert isinstance(get_provider("stripe"), StripeProvider)


def test_production_settings_do_not_define_the_switch():
    from pathlib import Path

    import config.settings as pkg

    for name in ("base.py", "production.py"):
        assert "PAYMENTS_E2E_GATEWAY" not in (Path(pkg.__file__).parent / name).read_text()


def test_seed_refuses_without_debug(settings):
    settings.DEBUG = False
    with pytest.raises(CommandError):
        call_command("seed_e2e_payments")
    assert not Plan.objects.filter(slug="e2e-pro").exists()


def test_seed_is_idempotent_with_debug_on(settings):
    settings.DEBUG = True
    call_command("seed_e2e_payments")
    call_command("seed_e2e_payments")
    assert Plan.objects.filter(slug="e2e-pro").count() == 1
    assert Package.objects.get(slug="e2e-pro-monthly").price_amount == 11400
    assert FeatureFlag.objects.get(key="checkout").is_enabled

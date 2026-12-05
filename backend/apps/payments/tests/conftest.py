"""Payment tests run with payments switched on, as a deployment that turned them on would be.

The default is OFF twice over (PAYMENTS_ENABLED and the `checkout` switch, see apps/payments/views.py).
Tests that check the OFF behaviour override these on purpose (tests/test_checkout_off.py).
"""
import pytest
from django.core.cache import cache


@pytest.fixture(autouse=True)
def _payments_on(settings, db):
    from apps.core.models import FeatureFlag

    settings.PAYMENTS_ENABLED = True
    FeatureFlag.objects.update_or_create(
        key="checkout", defaults={"label": "Checkout", "is_enabled": True, "category": "payments"})
    cache.clear()
    yield

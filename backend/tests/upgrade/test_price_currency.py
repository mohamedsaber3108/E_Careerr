"""Patch 03: prices of different currencies live side by side."""
import pytest
from django.core.management import call_command


@pytest.mark.django_db
def test_a_dollar_price_does_not_switch_off_the_pound_price():
    from apps.payments.models import Plan, PlanPrice
    from apps.payments.price_schedule import activate_price

    call_command("seed_pricing_catalog", verbosity=0)
    plan = Plan.objects.get(slug="employer-starter")
    egp = PlanPrice.objects.filter(plan=plan, interval="month", currency="EGP").first()
    PlanPrice.objects.filter(pk=egp.pk).update(is_active=True)
    usd = PlanPrice.objects.create(plan=plan, interval="month", currency="USD", amount=1500, version=99)
    activate_price(usd.pk)
    egp.refresh_from_db()
    assert egp.is_active

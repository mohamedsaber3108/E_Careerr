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
    # The same version number may exist in both currencies, and the pound SKU keeps its amount.
    before = egp.package.price_amount if egp.package else None
    v1 = PlanPrice.objects.create(plan=plan, interval="month", currency="USD", amount=1700, version=egp.version,
                                  package=egp.package)
    activate_price(v1.pk)
    if egp.package:
        egp.package.refresh_from_db()
        assert egp.package.price_amount == before


def test_amounts_follow_the_decimals_of_their_currency():
    from apps.payments.admin_pages import money
    from apps.payments.invoices import _money

    assert money(9900) == "99.00 EGP" and money(469, "JPY") == "469 JPY" and money(1500, "KWD") == "1.500 KWD"
    assert _money(-9905, "EGP") == "-99.05 EGP" and _money(1500, "KWD") == "1.500 KWD"


def test_the_page_uses_the_same_decimals_as_the_server():
    import re
    from pathlib import Path

    from apps.payments.fx import DECIMALS

    source = (Path(__file__).resolve().parents[3] / "frontend/src/lib/format.ts").read_text(encoding="utf-8")
    table = re.search(r"CURRENCY_DECIMALS[^{]*\{([^}]*)\}", source).group(1)
    assert {k: int(v) for k, v in re.findall(r"(\w{3}): (\d)", table)} == DECIMALS

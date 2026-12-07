"""P09: VAT line (inclusive) from the VAT terms fixed at order time, receipt email once, switch off by default."""
from unittest import mock

import pytest
from django.contrib.auth import get_user_model

from apps.core.models import FeatureFlag
from apps.payments import invoices, services
from apps.payments.models import FinancialAuditLog, Invoice, Package, Payment, PricingSetting

pytestmark = pytest.mark.django_db
User = get_user_model()


def _paid(total=11400, audience="individual"):
    user = User.objects.create_user(email=f"u{total}{audience}@example.com", password="x")
    pkg = Package.objects.create(name="Pro", slug=f"pro-{total}-{audience}", price_amount=total, audience=audience)
    order = services.create_order(user=user, package=pkg)
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP", provider="alexbank",
                                 status="pending")
    services.mark_order_paid(order=order, payment=pay)
    return order, Invoice.objects.get(order=order)


def _vat(**value):
    PricingSetting.objects.update_or_create(key="vat", defaults={"value_json": value})


def test_split_inclusive_keeps_the_total():
    from decimal import Decimal

    net, vat = invoices.split_inclusive(11400, Decimal(14))
    assert (net, vat) == (10000, 1400)
    for total in (1, 99, 12345, 99999):
        n, v = invoices.split_inclusive(total, Decimal("14"))
        assert n + v == total


def test_vat_line_written_at_payment_and_sums_to_the_total():
    _vat(rate_percent=14, individuals_price_includes_vat=True)
    _order, inv = _paid()
    line = inv.items.get(description__startswith="VAT ")
    assert line.description == "VAT 14% (included)" and line.amount == 1400
    assert sum(i.amount for i in inv.items.all()) == inv.total == 11400
    assert invoices.add_vat_line(inv).pk == line.pk  # idempotent
    assert inv.items.count() == 2


def test_no_vat_line_without_rate_when_switched_off_or_exclusive():
    PricingSetting.objects.filter(key="vat").delete()  # payments 0009 seeds one; test the no-setting case
    _order, inv = _paid(5000)
    assert inv.items.count() == 1  # no setting: no VAT
    _vat(rate_percent=14, active=False)
    _o1, inv1 = _paid(6000)
    assert inv1.items.count() == 1
    _vat(rate_percent=14, companies_price_includes_vat=False)
    _o2, inv2 = _paid(7000, audience="employer")
    assert invoices.add_vat_line(inv2) is None  # exclusive price: charge untouched, no line
    assert inv2.items.count() == 1


def test_companies_default_to_inclusive_like_everyone_else():
    _vat(rate_percent=14)
    _order, inv = _paid(11400, audience="employer")
    assert inv.items.filter(description__startswith="VAT ").get().amount == 1400


def test_receipt_sent_once_and_only_when_switched_on(settings):
    settings.PAYMENTS_ENABLED = True
    order, _inv = _paid()
    with mock.patch("apps.emails.service.EmailService.send_email", return_value=(True, "t")) as send:
        assert invoices.send_receipt(order) is False  # switch off by default
        send.assert_not_called()
        FeatureFlag.objects.update_or_create(key=invoices.RECEIPT_FLAG, defaults={"label": "x", "is_enabled": True})
        from django.core.cache import cache
        cache.clear()
        assert invoices.send_receipt(order) is True
        assert invoices.send_receipt(order) is False
        assert send.call_count == 1
    assert FinancialAuditLog.objects.filter(action="receipt.sent", entity_ref=order.reference).count() == 1


def test_p02_admin_vat_format_is_honoured():
    """The P02 pricing admin stores display_mode and audience_override; an exclusive audience gets no VAT line."""
    _vat(rate_percent=14, display_mode="inclusive", audience_override={"individual": "inclusive", "employer": "exclusive"})
    _o1, inv1 = _paid(11400)
    assert inv1.items.filter(description__startswith="VAT ").count() == 1
    _o2, inv2 = _paid(11400, audience="employer")
    assert inv2.items.count() == 1

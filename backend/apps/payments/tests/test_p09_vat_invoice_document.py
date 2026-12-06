"""P09: VAT arithmetic, VAT terms frozen per order, invoice document in EN and AR, receipt uses the same numbers."""
import re
from decimal import Decimal
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag
from apps.payments import invoices, services
from apps.payments.models import Coupon, InvoiceItem, Invoice, Package, Payment, PlanPrice, PricingSetting

pytestmark = pytest.mark.django_db
User = get_user_model()
REF = re.compile(r"^C-INV-\d{8}-[0-9A-Z]{8}$")


def _vat(rate=14, **extra):
    PricingSetting.objects.update_or_create(key="vat", defaults={"value_json": {"rate_percent": rate, **extra}})


def _paid(amount, *, audience="individual", coupon=None, email=None, company=None):
    user = User.objects.create_user(email=email or f"v{amount}{audience}{coupon and coupon.code}@example.com",
                                    password="x", first_name="Mona", last_name="Adel")
    pkg = Package.objects.create(name="Pro plan", slug=f"pkg-{user.pk}", price_amount=amount, audience=audience)
    order = services.create_order(user=user, package=pkg, coupon=coupon, company=company)
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP", provider="", status="pending")
    services.mark_order_paid(order=order, payment=pay)
    return order, Invoice.objects.get(order=order)


def _expected(gross, rate=Decimal(14)):
    from decimal import ROUND_HALF_UP

    net = int((Decimal(gross) * 100 / (100 + rate)).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return net, gross - net


def test_net_plus_vat_equals_gross_for_every_catalogue_price():
    call_command("seed_pricing_catalog", verbosity=0)
    rate = Decimal(14)
    prices = list(PlanPrice.objects.values_list("amount", flat=True))
    assert prices
    for gross in prices + list(range(1, 2000, 7)):
        net, vat = invoices.split_inclusive(int(gross), rate)
        assert isinstance(net, int) and isinstance(vat, int)
        assert net + vat == gross and (net, vat) == _expected(int(gross))


@pytest.mark.parametrize("kind,value", [("percent", 10), ("percent", 33), ("fixed", 1234), ("fixed", 1)])
def test_after_coupons_the_invoice_still_adds_up(kind, value):
    _vat()
    coupon = Coupon.objects.create(code=f"C{kind}{value}", discount_type=kind, value=value)
    order, inv = _paid(99900, coupon=coupon)
    doc = invoices.invoice_document(inv)
    assert order.total == order.subtotal - order.discount
    assert doc["net"] + doc["vat_amount"] == doc["total"] == order.total
    assert (doc["net"], doc["vat_amount"]) == _expected(order.total)
    assert all(isinstance(doc[k], int) for k in ("net", "vat_amount", "total", "discount", "subtotal"))


def test_changing_the_rate_affects_new_orders_only():
    _vat(14)
    user = User.objects.create_user(email="early@example.com", password="x")
    pkg = Package.objects.create(name="P", slug="p-early", price_amount=11400)
    early = services.create_order(user=user, package=pkg)  # created at 14%
    _o, paid_inv = _paid(11400, email="paid@example.com")
    before = list(paid_inv.items.values_list("description", "amount"))
    _vat(10)  # admin changes the rate
    # the early order is paid after the change: it keeps 14%
    pay = Payment.objects.create(order=early, amount=early.total, currency="EGP", provider="", status="pending")
    services.mark_order_paid(order=early, payment=pay)
    assert Invoice.objects.get(order=early).items.get(description__startswith="VAT ").description == "VAT 14% (included)"
    # the stored invoice never changes
    assert list(paid_inv.items.values_list("description", "amount")) == before
    # a new order uses 10%
    _o2, new_inv = _paid(11000, email="late@example.com")
    line = new_inv.items.get(description__startswith="VAT ")
    assert line.description == "VAT 10% (included)" and line.amount == 1000


def test_document_fields_seller_from_settings_and_not_set(settings):
    _vat()
    settings.BILLING_SELLER_NAME = ""
    settings.BILLING_SELLER_TAX_ID = ""
    order, inv = _paid(11400)
    doc = invoices.invoice_document(inv)
    assert doc["seller"] == {"name": None, "tax_id": None, "address": None}
    assert REF.match(doc["reference"]) and doc["reference"] == inv.reference
    assert doc["buyer"] == {"name": "Mona Adel", "email": order.user.email, "company": None}
    assert doc["currency"] == "EGP" and doc["vat_rate_percent"] == "14" and doc["vat_amount"] == 1400
    assert doc["lines"] == [{"description": "Pro plan", "quantity": 1, "unit_amount": 10000, "amount": 10000}]
    _s, text_en, html_en = invoices.render(doc, "en")
    assert "Seller: not set" in text_en and "Tax ID: not set" in text_en
    settings.BILLING_SELLER_NAME = "USAM Careers LLC"
    settings.BILLING_SELLER_TAX_ID = "123-456-789"
    doc = invoices.invoice_document(inv)
    _s, text_en, html_en = invoices.render(doc, "en")
    assert "Seller: USAM Careers LLC" in text_en and "Tax ID: 123-456-789" in text_en
    assert "VAT 14% (included): 14.00 EGP" in text_en and "Total paid: 114.00 EGP" in text_en
    assert 'dir="ltr"' in html_en and inv.reference in html_en


def test_arabic_rendering_is_rtl_with_the_same_numbers():
    _vat()
    _order, inv = _paid(11400)
    doc = invoices.invoice_document(inv)
    _s, text_ar, html_ar = invoices.render(doc, "ar")
    assert 'dir="rtl"' in html_ar and 'lang="ar"' in html_ar
    assert "الإجمالي المدفوع: 114.00 EGP" in text_ar and "14.00 EGP" in text_ar
    assert "ضريبة القيمة المضافة 14٪" in text_ar and "البائع: غير محدد" in text_ar
    assert inv.reference in text_ar


def test_html_escapes_buyer_input():
    _vat()
    user_email = "x@example.com"
    _order, inv = _paid(11400, email=user_email)
    inv.order.user.first_name = "<script>"
    inv.order.user.save()
    _s, _t, html = invoices.render(invoices.invoice_document(inv), "en")
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_invoice_endpoint_returns_the_document_and_html_in_both_languages():
    _vat()
    order, inv = _paid(11400)
    c = APIClient()
    c.force_authenticate(user=order.user)
    data = c.get(f"/api/v1/payments/invoices/{inv.reference}/").json()["data"]
    assert data["document"]["vat_amount"] == 1400 and data["document"]["net"] == 10000
    ar = c.get(f"/api/v1/payments/invoices/{inv.reference}/?view=html&lang=ar")
    assert ar.status_code == 200 and 'dir="rtl"' in ar.content.decode()
    other = APIClient()
    other.force_authenticate(user=User.objects.create_user(email="o@example.com", password="x"))
    assert other.get(f"/api/v1/payments/invoices/{inv.reference}/?view=html").status_code == 404


def test_admin_shows_missing_seller_fields(settings):
    settings.BILLING_SELLER_NAME = "USAM"
    settings.BILLING_SELLER_TAX_ID = ""
    settings.BILLING_SELLER_ADDRESS = ""
    admin = User.objects.create_user(email="adm@example.com", password="x", role="admin")
    c = APIClient()
    c.force_authenticate(user=admin)
    seller = c.get("/api/v1/payments/admin/provider-health/").json()["data"]["seller"]
    assert seller["name"] == "USAM" and seller["tax_id"] is None and set(seller["missing"]) == {"tax_id", "address"}


def test_receipt_email_uses_the_same_numbers_in_both_languages(settings):
    settings.PAYMENTS_ENABLED = True
    _vat()
    order, inv = _paid(11400)
    FeatureFlag.objects.update_or_create(key=invoices.RECEIPT_FLAG, defaults={"label": "x", "is_enabled": True})
    cache.clear()
    with mock.patch("apps.emails.service.EmailService.send_email", return_value=(True, "t")) as send:
        assert invoices.send_receipt(order) is True
    kw = send.call_args.kwargs
    doc = invoices.invoice_document(inv)
    _s, text_en, _h = invoices.render(doc, "en")
    _s, text_ar, html_ar = invoices.render(doc, "ar")
    assert text_en in kw["text_content"] and text_ar in kw["text_content"]
    assert html_ar in kw["html_content"] and kw["subject"] == f"Receipt {inv.reference}"
    assert "114.00 EGP" in kw["text_content"] and "14.00 EGP" in kw["text_content"]


def test_receipt_switch_is_off_by_default():
    _vat()
    order, _inv = _paid(11400)
    with mock.patch("apps.emails.service.EmailService.send_email") as send:
        assert invoices.send_receipt(order) is False
    send.assert_not_called()
    assert InvoiceItem.objects.count() == 2

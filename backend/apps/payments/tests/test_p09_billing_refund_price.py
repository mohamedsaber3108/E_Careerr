"""P09 AUDIT 12.4: refund reverses the entitlement and is audited; the price is always the server's; no card data in logs."""
import logging
import re

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag
from apps.payments import addons, services
from apps.payments.models import (AddonPurchase, FinancialAuditLog, Order, Package, Payment, Plan, PlanPrice,
                                  PricingSetting, Subscription)

pytestmark = pytest.mark.django_db
User = get_user_model()


def _plan_payment(email="r@example.com"):
    user = User.objects.create_user(email=email, password="x")
    plan = Plan.objects.create(slug=f"rp-{email}", name_en="Pro", name_ar="برو", audience="individual")
    pkg = Package.objects.create(name="Pro", slug=f"pro-{email}", price_amount=10000, interval="month")
    PlanPrice.objects.create(plan=plan, package=pkg, interval="month", amount=10000, version=1, is_active=True)
    order = services.create_order(user=user, package=pkg)
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP", provider="", status="pending")
    services.mark_order_paid(order=order, payment=pay)
    return order, pay


def test_full_refund_cancels_the_subscription_and_is_audited():
    order, pay = _plan_payment()
    assert Subscription.objects.get().status == "active"
    services.refund_payment(payment=pay, reason="customer asked")
    assert Subscription.objects.get().status == "cancelled"
    log = FinancialAuditLog.objects.get(action="refund.issued")
    assert log.after["entitlement_revoked"] is True and log.context["order"] == order.reference


def test_partial_refund_keeps_the_entitlement():
    _order, pay = _plan_payment("p@example.com")
    services.refund_payment(payment=pay, amount=1000, reason="goodwill")
    assert Subscription.objects.get().status == "active"
    assert FinancialAuditLog.objects.get(action="refund.issued").after["entitlement_revoked"] is False


def test_full_refund_revokes_the_addon_purchase():
    user = User.objects.create_user(email="ad@example.com", password="x")
    pkg = Package.objects.create(name="Pack", slug="addon-r", price_amount=4900)
    PricingSetting.objects.create(key="addons", value_json={"addon-r": {"grants": {"voice_interviews": 5}}})
    order = services.create_order(user=user, package=pkg)
    pay = Payment.objects.create(order=order, amount=4900, currency="EGP", provider="", status="pending")
    services.mark_order_paid(order=order, payment=pay)
    addons.fulfil(order)
    assert AddonPurchase.objects.get().revoked_at is None
    services.refund_payment(payment=pay, reason="x")
    assert AddonPurchase.objects.get().revoked_at is not None


@pytest.fixture
def checkout(settings):
    settings.PAYMENTS_ENABLED = True
    FeatureFlag.objects.update_or_create(key="checkout", defaults={"label": "x", "is_enabled": True})
    cache.clear()
    user = User.objects.create_user(email="c@example.com", password="x")
    pkg = Package.objects.create(name="Pro", slug="pro-chk", price_amount=10000)
    c = APIClient()
    c.force_authenticate(user=user)
    return c, pkg


def test_tampered_amount_in_the_request_is_ignored(checkout):
    c, pkg = checkout
    from unittest import mock

    from apps.payments.providers.base import ProviderResult

    with mock.patch("apps.payments.views.get_provider") as gp:
        gp.return_value.create_payment.return_value = ProviderResult(ok=True, provider_reference="pi_x",
                                                                     checkout_url="https://pay.example/x")
        r = c.post("/api/v1/payments/checkout/", {"package": "pro-chk", "provider": "stripe", "amount": 1,
                                                   "total": 1, "price": 1, "currency": "USD"}, format="json")
    assert r.status_code == 200
    order = Order.objects.get()
    assert order.total == 10000 and order.currency == "EGP"
    assert Payment.objects.get().amount == 10000
    assert gp.return_value.create_payment.call_args.kwargs["amount"] == 10000


def test_no_card_number_in_logs_on_the_checkout_path(checkout, caplog):
    c, pkg = checkout
    pan = "4111111111111111"
    with caplog.at_level(logging.DEBUG):
        c.post("/api/v1/payments/checkout/", {"package": "pro-chk", "provider": "alexbank", "card": pan,
                                               "cardNumber": pan, "coupon": pan}, format="json")
        c.post("/api/v1/payments/checkout/", {"package": "pro-chk", "provider": "stripe", "card_number": pan},
               format="json")
    text = "\n".join(r.getMessage() + " " + str(getattr(r, "__dict__", {}).get("args", "")) for r in caplog.records)
    assert pan not in text
    assert not re.search(r"(?<!\d)\d{13,19}(?!\d)", text), "a PAN-like digit run reached the logs"

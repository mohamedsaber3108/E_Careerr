"""P09 AUDIT 12.4 money scenarios: duplicate and out-of-order webhooks, late payment for a cancelled order."""
import itertools
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.core.models import AdminNotification
from apps.payments import services
from apps.payments.models import (AddonPurchase, FinancialAuditLog, Invoice, LedgerTransaction, Order, Package,
                                  Payment, Plan, PlanPrice, PricingSetting, Refund, Subscription)

pytestmark = pytest.mark.django_db
User = get_user_model()
URL = "/api/v1/payments/webhooks/stripe/"
_ids = itertools.count(1)


class FakeProvider:
    def __init__(self):
        self.event = {}

    def parse_webhook(self, *, body, headers):
        return dict(self.event)


@pytest.fixture
def hook():
    fake = FakeProvider()
    with mock.patch("apps.payments.views.get_provider", return_value=fake):
        yield fake


def _send(fake, payment, status, event_id=None, **extra):
    fake.event = {"event_id": event_id or f"evt-{next(_ids)}", "event_type": f"payment.{status}",
                  "provider_reference": payment.provider_reference, "status": status,
                  "signature_valid": True, "raw": {}, "amount": payment.amount, "currency": payment.currency, **extra}
    return APIClient().post(URL, {}, format="json")


@pytest.fixture
def plan_order():
    user = User.objects.create_user(email="w@example.com", password="x")
    plan = Plan.objects.create(slug="wp", name_en="Pro", name_ar="برو", audience="individual")
    pkg = Package.objects.create(name="Pro", slug="pro-w", price_amount=10000, interval="month")
    PlanPrice.objects.create(plan=plan, package=pkg, interval="month", amount=10000, version=1, is_active=True)
    order = services.create_order(user=user, package=pkg)
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP", provider="stripe",
                                 provider_reference="pi_123", status=Payment.Status.PROCESSING)
    order.status = Order.Status.PENDING
    order.save()
    return order, pay


def test_same_event_twice_grants_once(hook, plan_order):
    order, pay = plan_order
    assert _send(hook, pay, "paid", event_id="evt-A").status_code == 200
    assert _send(hook, pay, "paid", event_id="evt-A").status_code == 200
    assert Subscription.objects.count() == 1 and Invoice.objects.filter(order=order).count() == 1
    assert LedgerTransaction.objects.count() == 1


def test_same_payment_under_two_event_ids_grants_once(hook, plan_order):
    order, pay = plan_order
    _send(hook, pay, "paid")
    _send(hook, pay, "paid")
    assert Subscription.objects.count() == 1 and Invoice.objects.filter(order=order).count() == 1
    assert LedgerTransaction.objects.count() == 1


def test_addon_webhook_twice_grants_once(hook):
    user = User.objects.create_user(email="a@example.com", password="x")
    pkg = Package.objects.create(name="Pack", slug="addon-pack", price_amount=4900)
    PricingSetting.objects.create(key="addons", value_json={"addon-pack": {"grants": {"voice_interviews": 5}}})
    order = services.create_order(user=user, package=pkg)
    pay = Payment.objects.create(order=order, amount=4900, currency="EGP", provider="stripe",
                                 provider_reference="pi_addon", status=Payment.Status.PROCESSING)
    _send(hook, pay, "paid")
    _send(hook, pay, "paid")
    assert AddonPurchase.objects.filter(order=order).count() == 1


def test_paid_after_failed_ends_paid(hook, plan_order):
    order, pay = plan_order
    _send(hook, pay, "failed")
    pay.refresh_from_db(); order.refresh_from_db()
    assert pay.status == "failed" and order.status == "failed"
    assert _send(hook, pay, "paid").status_code == 200
    pay.refresh_from_db(); order.refresh_from_db()
    assert (pay.status, order.status) == ("succeeded", "paid")
    assert Subscription.objects.count() == 1
    assert FinancialAuditLog.objects.filter(action="payment.reopened", entity_ref=pay.reference).exists()


def test_failed_after_paid_is_ignored(hook, plan_order):
    order, pay = plan_order
    _send(hook, pay, "paid")
    _send(hook, pay, "failed")
    pay.refresh_from_db(); order.refresh_from_db()
    assert (pay.status, order.status) == ("succeeded", "paid")


def test_refund_before_paid_ends_refunded_with_no_entitlement(hook, plan_order):
    order, pay = plan_order
    _send(hook, pay, "refunded")
    pay.refresh_from_db()
    assert pay.status == "processing" and Refund.objects.count() == 0  # nothing to reverse yet
    _send(hook, pay, "paid")
    pay.refresh_from_db(); order.refresh_from_db()
    assert (pay.status, order.status) == ("refunded", "refunded")
    assert Refund.objects.get().status == "succeeded"
    assert Subscription.objects.get().status == "cancelled"


def test_refund_after_paid_does_not_call_the_provider_again(hook, plan_order):
    order, pay = plan_order
    _send(hook, pay, "paid")
    with mock.patch("apps.payments.providers.get_provider") as gp:
        _send(hook, pay, "refunded")
        gp.assert_not_called()
    pay.refresh_from_db()
    assert pay.status == "refunded" and Refund.objects.count() == 1
    _send(hook, pay, "refunded")  # a second refund event does not refund twice
    assert Refund.objects.count() == 1


def test_late_payment_for_a_cancelled_order_cannot_complete_it(hook, plan_order):
    order, pay = plan_order
    order.status = Order.Status.CANCELLED
    order.save()
    r = _send(hook, pay, "paid")
    assert r.status_code == 200
    order.refresh_from_db(); pay.refresh_from_db()
    assert order.status == "cancelled" and pay.status != "succeeded"
    assert Subscription.objects.count() == 0 and Invoice.objects.count() == 0 and LedgerTransaction.objects.count() == 0
    assert FinancialAuditLog.objects.filter(action="payment.late_for_closed_order").exists()
    assert AdminNotification.objects.filter(severity="critical", dedupe_key=f"payments:late:{order.reference}").exists()


def test_mark_order_paid_refuses_a_cancelled_order(plan_order):
    order, pay = plan_order
    order.status = Order.Status.CANCELLED
    order.save()
    with pytest.raises(services.OrderClosed):
        services.mark_order_paid(order=order, payment=pay)
    assert Invoice.objects.count() == 0


def test_tampered_webhook_amount_is_not_processed(hook, plan_order):
    order, pay = plan_order
    r = _send(hook, pay, "paid", amount=1)
    assert r.status_code == 409
    order.refresh_from_db()
    assert order.status == "pending" and Subscription.objects.count() == 0

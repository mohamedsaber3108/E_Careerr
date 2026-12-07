"""P09 review Mediums: paid event needs amount+currency, over-refund event is acknowledged, early partial refund."""
import itertools
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.payments import services
from apps.payments.models import FinancialAuditLog, Order, Package, Payment, Plan, PlanPrice, Refund, WebhookEvent

pytestmark = pytest.mark.django_db
User = get_user_model()
URL = "/api/v1/payments/webhooks/stripe/"
_ids = itertools.count(1)


class FakeProvider:
    event = {}

    def parse_webhook(self, *, body, headers):
        return dict(self.event)


@pytest.fixture
def hook():
    fake = FakeProvider()
    with mock.patch("apps.payments.views.get_provider", return_value=fake):
        yield fake


@pytest.fixture
def open_payment():
    user = User.objects.create_user(email="wv@example.com", password="x")
    plan = Plan.objects.create(slug="wv", name_en="Pro", name_ar="برو", audience="individual")
    pkg = Package.objects.create(name="Pro", slug="pro-wv", price_amount=10000, interval="month")
    PlanPrice.objects.create(plan=plan, package=pkg, interval="month", amount=10000, version=1, is_active=True)
    order = services.create_order(user=user, package=pkg)
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP", provider="stripe",
                                 provider_reference="pi_wv", status=Payment.Status.PROCESSING)
    order.status = Order.Status.PENDING
    order.save()
    return pay


def _send(fake, pay, status, **extra):
    fake.event = {"event_id": f"evt-{next(_ids)}", "event_type": f"payment.{status}",
                  "provider_reference": pay.provider_reference, "status": status, "signature_valid": True,
                  "raw": {}, **extra}
    return APIClient().post(URL, {}, format="json")


def test_paid_event_without_amount_is_not_trusted(hook, open_payment):
    r = _send(hook, open_payment, "paid", currency="EGP")
    assert r.status_code == 409
    open_payment.order.refresh_from_db()
    assert open_payment.order.status == "pending"


def test_paid_event_without_currency_is_not_trusted(hook, open_payment):
    assert _send(hook, open_payment, "paid", amount=open_payment.amount).status_code == 409


def test_refund_event_over_the_remaining_amount_is_acknowledged_not_retried(hook, open_payment):
    pay = open_payment
    _send(hook, pay, "paid", amount=pay.amount, currency="EGP")
    r = _send(hook, pay, "refunded", amount=pay.amount + 1, currency="EGP")
    assert r.status_code == 200
    assert Refund.objects.count() == 0
    assert FinancialAuditLog.objects.filter(action="refund.webhook_mismatch").exists()
    assert WebhookEvent.objects.filter(status=WebhookEvent.Status.IGNORED).exists()


def test_two_deliveries_holding_stale_rows_complete_the_order_once(open_payment):
    from apps.payments import webhook_events
    from apps.payments.models import Invoice, LedgerTransaction

    first = Payment.objects.select_related("order").get(pk=open_payment.pk)
    second = Payment.objects.select_related("order").get(pk=open_payment.pk)  # read before the first finished
    event = {"status": "paid", "amount": open_payment.amount, "currency": "EGP"}
    webhook_events.apply(event, first)
    webhook_events.apply(event, second)
    assert Invoice.objects.filter(order=open_payment.order).count() == 1
    assert LedgerTransaction.objects.count() == 1


def test_early_partial_refund_refunds_only_that_amount_once(hook, open_payment):
    pay = open_payment
    _send(hook, pay, "refunded", amount=3000, currency="EGP")
    _send(hook, pay, "paid", amount=pay.amount, currency="EGP")
    _send(hook, pay, "paid", amount=pay.amount, currency="EGP")  # a repeated paid event under a new event id
    pay.refresh_from_db()
    refunds = list(Refund.objects.filter(payment=pay))
    assert [r.amount for r in refunds] == [3000]
    assert pay.status == "succeeded"

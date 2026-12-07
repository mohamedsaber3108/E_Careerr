"""P09 review High 1: a refund webhook that echoes our own partial refund must not post a second reversal."""
import itertools
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.payments import services
from apps.payments.models import LedgerTransaction, Order, Package, Payment, Plan, PlanPrice, Refund
from apps.payments.providers.base import ProviderResult

pytestmark = pytest.mark.django_db
User = get_user_model()
URL = "/api/v1/payments/webhooks/stripe/"
_ids = itertools.count(1)


class FakeProvider:
    def __init__(self):
        self.event = {}

    def parse_webhook(self, *, body, headers):
        return dict(self.event)

    def refund_payment(self, *, provider_reference, amount):
        return ProviderResult(ok=True, provider_reference="re_1", status="succeeded", raw={})


@pytest.fixture
def paid_payment():
    user = User.objects.create_user(email="echo@example.com", password="x")
    plan = Plan.objects.create(slug="ep", name_en="Pro", name_ar="برو", audience="individual")
    pkg = Package.objects.create(name="Pro", slug="pro-echo", price_amount=10000, interval="month")
    PlanPrice.objects.create(plan=plan, package=pkg, interval="month", amount=10000, version=1, is_active=True)
    order = services.create_order(user=user, package=pkg)
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP", provider="stripe",
                                 provider_reference="pi_echo", status=Payment.Status.PROCESSING)
    order.status = Order.Status.PENDING
    order.save()
    services.mark_order_paid(order=order, payment=pay)
    pay.refresh_from_db()
    return pay


def _echo(fake, pay, **extra):
    fake.event = {"event_id": f"evt-{next(_ids)}", "event_type": "refund.created",
                  "provider_reference": pay.provider_reference, "status": "refunded", "signature_valid": True,
                  "raw": {}, "amount": 3000, "currency": pay.currency, **extra}
    return APIClient().post(URL, {}, format="json")


def _staff_partial_refund(fake, pay):
    with mock.patch("apps.payments.providers.get_provider", return_value=fake):
        return services.refund_payment(payment=pay, amount=3000, reason="staff")


def test_partial_refund_echo_by_refund_id_posts_one_reversal_only(paid_payment):
    fake = FakeProvider()
    refund = _staff_partial_refund(fake, paid_payment)
    assert refund.provider_refund_id == "re_1" and refund.provider == "stripe"
    before = LedgerTransaction.objects.count()
    with mock.patch("apps.payments.views.get_provider", return_value=fake):
        assert _echo(fake, paid_payment, refund_id="re_1").status_code == 200
    assert Refund.objects.filter(payment=paid_payment).count() == 1
    assert LedgerTransaction.objects.count() == before


def test_partial_refund_echo_without_id_matches_same_amount(paid_payment):
    fake = FakeProvider()
    _staff_partial_refund(fake, paid_payment)
    before = LedgerTransaction.objects.count()
    with mock.patch("apps.payments.views.get_provider", return_value=fake):
        _echo(fake, paid_payment)
    assert Refund.objects.filter(payment=paid_payment).count() == 1
    assert LedgerTransaction.objects.count() == before


def test_a_different_gateway_refund_is_still_booked(paid_payment):
    fake = FakeProvider()
    _staff_partial_refund(fake, paid_payment)
    with mock.patch("apps.payments.views.get_provider", return_value=fake):
        _echo(fake, paid_payment, refund_id="re_other", amount=2000)
    assert Refund.objects.filter(payment=paid_payment).count() == 2

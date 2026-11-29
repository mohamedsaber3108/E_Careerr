"""MPGS P2a confirm_order. The gateway is mocked: no network call is made."""
import pytest
from django.contrib.auth import get_user_model

from apps.payments import mpgs_confirm as mc
from apps.payments.models import (
    FinancialAuditLog, Invoice, Order, Package, Payment, PaymentAttempt,
)
from apps.payments.providers import mpgs_client as c

User = get_user_model()
pytestmark = pytest.mark.django_db


class FakeResp:
    status_code = 200

    def __init__(self, data):
        self._d = data

    def json(self):
        return self._d


@pytest.fixture
def order():
    user = User.objects.create_user(email="cf@test.com", password="pw12345x")
    pkg = Package.objects.create(name="Pro", slug="pro", price_amount=25000, currency="EGP")
    return Order.objects.create(user=user, package=pkg, subtotal=25000, total=25000,
                                currency="EGP", status=Order.Status.PENDING)


@pytest.fixture
def payment(order):
    p = Payment.objects.create(order=order, amount=25000, currency="EGP", provider="alexbank",
                               status=Payment.Status.PENDING, provider_reference=order.reference)
    PaymentAttempt.objects.create(payment=p, provider="alexbank", succeeded=True,
                                  response_payload={"successIndicator": "abc123"})
    return p


@pytest.fixture
def gw(monkeypatch, settings, order):
    settings.PAYMENTS_ENABLED = True
    settings.MPGS_MERCHANT_ID = "TESTMERCH"
    settings.MPGS_API_PASSWORD = "pw-test"
    settings.MPGS_BASE_URL = "https://gw.example.test"
    state = {"calls": [], "data": {
        "id": order.reference, "result": "SUCCESS", "status": "CAPTURED",
        "totalCapturedAmount": "250.00", "currency": "EGP"}}

    def fake_get(url, **kw):
        state["calls"].append(url)
        return FakeResp(state["data"])
    monkeypatch.setattr(c.requests, "get", fake_get)
    return state


def test_paid_once_and_second_call_has_no_double_effect(order, payment, gw):
    assert mc.confirm_order(order.reference, "abc123") == mc.PAID
    order.refresh_from_db()
    payment.refresh_from_db()
    assert order.status == Order.Status.PAID
    assert payment.status == Payment.Status.SUCCEEDED
    assert mc.confirm_order(order.reference, "abc123") == mc.ALREADY_PAID
    assert len(gw["calls"]) == 1
    assert Invoice.objects.filter(order=order).count() == 1


def test_any_stored_indicator_is_accepted_and_none_skips_precheck(order, payment, gw):
    PaymentAttempt.objects.create(payment=payment, provider="alexbank", succeeded=True,
                                  response_payload={"successIndicator": "def456"})
    assert mc.confirm_order(order.reference, "def456") == mc.PAID


def test_no_indicator_still_needs_the_gateway_proof(order, payment, gw):
    gw["data"] = {**gw["data"], "status": "AUTHORIZED"}
    assert mc.confirm_order(order.reference) == mc.NOT_PAID
    assert len(gw["calls"]) == 1


def test_wrong_indicator_is_refused_with_no_gateway_call(order, payment, gw):
    for bad in ("zzz", "", 123, ["abc123"]):
        assert mc.confirm_order(order.reference, bad) == mc.REFUSED
    assert gw["calls"] == []
    order.refresh_from_db()
    assert order.status == Order.Status.PENDING


def test_amount_mismatch_goes_to_review_not_paid(order, payment, gw):
    gw["data"] = {**gw["data"], "totalCapturedAmount": "100.00"}
    assert mc.confirm_order(order.reference, "abc123") == mc.REVIEW
    order.refresh_from_db()
    payment.refresh_from_db()
    assert order.status == Order.Status.PENDING
    assert payment.status == Payment.Status.PROCESSING
    assert FinancialAuditLog.objects.filter(action="payment.review",
                                            entity_ref=payment.reference).count() == 1
    # A second call stays in review and does not call the gateway again.
    assert mc.confirm_order(order.reference, "abc123") == mc.REVIEW
    assert len(gw["calls"]) == 1


def test_wrong_currency_goes_to_review(order, payment, gw):
    gw["data"] = {**gw["data"], "currency": "USD"}
    assert mc.confirm_order(order.reference, "abc123") == mc.REVIEW
    order.refresh_from_db()
    assert order.status == Order.Status.PENDING


def test_order_total_changed_after_session_is_a_mismatch(order, payment, gw):
    order.total = 30000
    order.save()
    assert mc.confirm_order(order.reference, "abc123") == mc.REVIEW
    order.refresh_from_db()
    assert order.status == Order.Status.PENDING


def test_gateway_failed_is_not_paid_and_stays_open(order, payment, gw):
    gw["data"] = {**gw["data"], "result": "FAILURE", "status": "FAILED"}
    assert mc.confirm_order(order.reference, "abc123") == mc.NOT_PAID
    order.refresh_from_db()
    payment.refresh_from_db()
    assert order.status == Order.Status.PENDING
    assert payment.status == Payment.Status.PENDING

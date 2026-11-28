"""MPGS P1 session endpoint. The gateway is mocked: no network call is made."""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.payments.models import Order, Package, Payment, PaymentAttempt
from apps.payments.providers import mpgs_client as c

User = get_user_model()
pytestmark = pytest.mark.django_db
URL = "/api/v1/payments/mpgs/session/"


class FakeResp:
    status_code = 201

    def json(self):
        return {"result": "SUCCESS", "session": {"id": "SESSION0001"},
                "successIndicator": "abc123"}


@pytest.fixture
def user():
    return User.objects.create_user(email="mpgs@test.com", password="pw12345x")


@pytest.fixture
def client(user):
    cl = APIClient()
    cl.force_authenticate(user=user)
    return cl


@pytest.fixture
def order(user):
    pkg = Package.objects.create(name="Pro", slug="pro", price_amount=25000, currency="EGP")
    return Order.objects.create(user=user, package=pkg, subtotal=25000, total=25000,
                                currency="EGP", status=Order.Status.PENDING)


@pytest.fixture
def gateway(monkeypatch, settings):
    settings.PAYMENTS_ENABLED = True
    settings.MPGS_MERCHANT_ID = "TESTMERCH"
    settings.MPGS_API_PASSWORD = "pw-test"
    settings.MPGS_BASE_URL = "https://gw.example.test"
    seen = []
    monkeypatch.setattr(c.requests, "post", lambda url, **kw: seen.append(kw) or FakeResp())
    return seen


def test_creates_session_for_own_order_amount_from_server(client, order, gateway):
    # An amount sent by the browser is ignored.
    r = client.post(URL, {"order": order.reference, "amount": 1}, format="json")
    assert r.status_code == 200
    assert r.json()["data"]["session_id"] == "SESSION0001"
    assert "successIndicator" not in r.content.decode()
    assert gateway[0]["json"]["order"]["amount"] == "250.00"
    pay = Payment.objects.get(order=order)
    assert pay.provider_reference == order.reference and pay.amount == 25000
    stored = PaymentAttempt.objects.get(payment=pay).response_payload
    assert stored["successIndicator"] == "abc123"


def test_disabled_flag_refuses_and_never_calls_gateway(client, order, gateway, settings):
    settings.PAYMENTS_ENABLED = False
    r = client.post(URL, {"order": order.reference}, format="json")
    assert r.status_code == 503
    assert gateway == []
    assert Payment.objects.count() == 0


def test_missing_env_is_503_and_never_calls_gateway(client, order, gateway, settings):
    settings.MPGS_API_PASSWORD = ""
    r = client.post(URL, {"order": order.reference}, format="json")
    assert r.status_code == 503
    assert gateway == []


def test_other_users_order_is_404(order, gateway):
    other = User.objects.create_user(email="o@test.com", password="pw12345x")
    cl = APIClient()
    cl.force_authenticate(user=other)
    assert cl.post(URL, {"order": order.reference}, format="json").status_code == 404
    assert gateway == []


def test_paid_order_and_missing_order_field_are_404(client, order, gateway):
    assert client.post(URL, {}, format="json").status_code == 404
    order.status = Order.Status.PAID
    order.save()
    assert client.post(URL, {"order": order.reference}, format="json").status_code == 404
    assert gateway == []


def test_requires_login(order, gateway):
    assert APIClient().post(URL, {"order": order.reference}, format="json").status_code in (401, 403)

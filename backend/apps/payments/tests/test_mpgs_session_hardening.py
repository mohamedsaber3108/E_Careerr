"""MPGS P2a hardening. The gateway is mocked: no network call is made."""
import pytest
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.payments.models import Order, Package, Payment, PaymentAttempt
from apps.payments.providers import mpgs_client as c
from apps.payments.providers.alexbank_provider import AlexBankConfigError, AlexBankError
from apps.payments.providers.mpgs_operations import retrieve_order

User = get_user_model()
pytestmark = pytest.mark.django_db
URL = "/api/v1/payments/mpgs/session/"


class FakeResp:
    status_code = 201

    def json(self):
        return {"result": "SUCCESS", "session": {"id": "SESSION0001"},
                "successIndicator": "abc123"}


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    cache.clear()


@pytest.fixture
def user():
    return User.objects.create_user(email="h@test.com", password="pw12345x")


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
    monkeypatch.setattr(c.requests, "get", lambda url, **kw: seen.append(kw) or FakeResp())
    return seen


def test_http_base_url_is_refused_with_no_call(client, order, gateway, settings):
    settings.MPGS_BASE_URL = "http://gw.example.test"
    with pytest.raises(AlexBankConfigError, match="https://"):
        c._require_ready()
    assert client.post(URL, {"order": order.reference}, format="json").status_code == 503
    assert gateway == []


def test_throttle_blocks_next_call_with_no_gateway_call(client, order, gateway, settings):
    settings.MPGS_SESSION_THROTTLE_RATE = "2/min"
    for _ in range(2):
        assert client.post(URL, {"order": order.reference}, format="json").status_code == 200
    assert client.post(URL, {"order": order.reference}, format="json").status_code == 429
    assert len(gateway) == 2


def test_provider_error_is_502(client, order, gateway, monkeypatch):
    def boom(url, **kw):
        raise c.requests.RequestException("down")
    monkeypatch.setattr(c.requests, "post", boom)
    r = client.post(URL, {"order": order.reference}, format="json")
    assert r.status_code == 502
    assert "down" not in r.content.decode()


def test_zero_total_is_400_and_no_call(client, order, gateway):
    order.total = 0
    order.save()
    assert client.post(URL, {"order": order.reference}, format="json").status_code == 400
    assert gateway == [] and Payment.objects.count() == 0


def test_second_call_reuses_the_same_payment_row(client, order, gateway):
    for _ in range(2):
        assert client.post(URL, {"order": order.reference}, format="json").status_code == 200
    assert Payment.objects.filter(order=order).count() == 1
    assert PaymentAttempt.objects.count() == 2  # one stored indicator per session


def test_payment_under_review_blocks_new_session(client, order, gateway):
    Payment.objects.create(order=order, amount=25000, currency="EGP", provider="alexbank",
                           status=Payment.Status.PROCESSING, provider_reference=order.reference)
    assert client.post(URL, {"order": order.reference}, format="json").status_code == 409
    assert gateway == []


def test_retrieve_order_bad_id_raises_and_makes_no_call(gateway):
    for bad in ("bad id", "X-ORD-20260924-7QK3M9XA", "c-ord-20260924-7qk3m9xa", ""):
        with pytest.raises(AlexBankError):
            retrieve_order(bad)
    assert gateway == []


def test_attempt_admin_hides_the_success_indicator(user):
    user.is_staff = user.is_superuser = True
    user.save()
    ma = admin.site._registry[PaymentAttempt]
    req = RequestFactory().get("/")
    req.user = user
    assert "response_payload" not in ma.get_fields(req)
    assert "request_payload" not in ma.get_fields(req)
    assert "response_payload" not in ma.list_display

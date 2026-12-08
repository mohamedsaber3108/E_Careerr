"""Plan checkout through MPGS hosted checkout, the return endpoint and the availability endpoint.
The gateway is mocked (requests.post / requests.get on mpgs_client): no network call is made."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag
from apps.payments import mpgs_confirm as mc
from apps.payments.models import Order, Package, Payment, PaymentAttempt, WebhookEvent
from apps.payments.providers import mpgs_client as c

User = get_user_model()
pytestmark = pytest.mark.django_db
CHECKOUT = "/api/v1/payments/checkout/"
RETURN = "/api/v1/payments/mpgs/return/"
AVAILABLE = "/api/v1/payments/checkout/available/"


class FakeResp:
    def __init__(self, data, code=200):
        self._d, self.status_code = data, code

    def json(self):
        return self._d


def _flag(on=True):
    FeatureFlag.objects.update_or_create(key="checkout", defaults={"label": "x", "is_enabled": on})
    cache.clear()


def _client(email):
    u = User.objects.create_user(email=email, password="pw12345x")
    cl = APIClient()
    cl.force_authenticate(user=u)
    return u, cl


@pytest.fixture(autouse=True)
def cfg(settings):
    cache.clear()
    settings.PAYMENTS_ENABLED = True
    settings.PAYMENTS_TEST_USERS = ["staff@example.test"]
    settings.MPGS_MERCHANT_ID = "TESTMERCH"
    settings.MPGS_API_PASSWORD = "pw-test"
    settings.MPGS_BASE_URL = "https://gw.example.test"
    _flag(True)


@pytest.fixture
def gw(monkeypatch):
    state = {"gets": 0, "posts": 0, "order": {"result": "SUCCESS", "status": "CAPTURED",
                                              "totalCapturedAmount": "250.00", "currency": "EGP"}}

    def post(url, **kw):
        state["posts"] += 1
        return FakeResp({"result": "SUCCESS", "session": {"id": "SESSION0001"}, "successIndicator": "ind123"}, 201)

    def get(url, **kw):
        state["gets"] += 1
        return FakeResp({"id": state["ref"], **state["order"]})
    monkeypatch.setattr(c.requests, "post", post)
    monkeypatch.setattr(c.requests, "get", get)
    return state


@pytest.fixture
def pkg():
    return Package.objects.create(name="Pro", slug="pro-plan", price_amount=25000, currency="EGP", audience="individual")


def _start(cl, gw):
    r = cl.post(CHECKOUT, {"package": "pro-plan", "provider": "alexbank"}, format="json")
    assert r.status_code == 200, r.content
    ref = r.json()["data"]["order"]
    gw["ref"] = ref
    return r.json()["data"], ref


def test_checkout_alexbank_returns_gateway_session_for_listed_user(pkg, gw):
    _u, cl = _client("staff@example.test")
    data, ref = _start(cl, gw)
    assert data["session_id"] == "SESSION0001" and data["checkout_url"] == ""
    assert data["gateway_base"] == "https://gw.example.test"
    o = Order.objects.get(reference=ref)
    assert o.status == Order.Status.PENDING and o.total == 25000
    p = Payment.objects.get(order=o)
    assert p.provider == "alexbank" and p.provider_reference == ref and p.status == Payment.Status.PENDING
    assert PaymentAttempt.objects.filter(payment=p).count() == 1


def test_checkout_alexbank_refused_for_user_outside_test_list(pkg, gw):
    _u, cl = _client("other@example.test")
    r = cl.post(CHECKOUT, {"package": "pro-plan", "provider": "alexbank"}, format="json")
    assert r.status_code == 503 and r.json()["errors"]["code"] == "payments_disabled"
    assert Order.objects.count() == 0 and gw["posts"] == 0


def test_return_refuses_unknown_and_foreign_orders_without_calling_gateway(pkg, gw, settings):
    _u, mine = _client("staff@example.test")
    _data, ref = _start(mine, gw)
    gw["posts"] = gw["gets"] = 0
    assert mine.get(RETURN, {"order": "C-ORD-20260101-ZZZZZZZZ"}).status_code == 404
    assert mine.get(RETURN).status_code == 404
    other = User.objects.create_user(email="staff2@example.test", password="pw12345x")
    settings.PAYMENTS_TEST_USERS = ["staff@example.test", "staff2@example.test"]
    cl2 = APIClient()
    cl2.force_authenticate(user=other)
    assert cl2.get(RETURN, {"order": ref}).status_code == 404
    assert gw["gets"] == 0


def test_return_grants_only_after_gateway_verifies(pkg, gw):
    _u, cl = _client("staff@example.test")
    _data, ref = _start(cl, gw)
    gw["order"] = {"result": "SUCCESS", "status": "AUTHENTICATION_INITIATED",
                   "totalCapturedAmount": "0", "currency": "EGP"}
    r = cl.get(RETURN, {"order": ref, "resultIndicator": "ind123"})
    assert r.json()["data"]["state"] == "pending"
    assert Order.objects.get(reference=ref).status != Order.Status.PAID
    gw["order"] = {"result": "SUCCESS", "status": "CAPTURED", "totalCapturedAmount": "250.00", "currency": "EGP"}
    r = cl.get(RETURN, {"order": ref, "resultIndicator": "ind123"})
    assert r.json()["data"]["state"] == "verified"
    assert Order.objects.get(reference=ref).status == Order.Status.PAID


def test_return_with_wrong_indicator_is_failed_and_grants_nothing(pkg, gw):
    _u, cl = _client("staff@example.test")
    _data, ref = _start(cl, gw)
    gets = gw["gets"]
    r = cl.get(RETURN, {"order": ref, "resultIndicator": "forged"})
    assert r.json()["data"]["state"] == "failed"
    assert gw["gets"] == gets and Order.objects.get(reference=ref).status != Order.Status.PAID


def test_return_is_idempotent_with_the_webhook(pkg, gw, settings):
    _u, cl = _client("staff@example.test")
    _data, ref = _start(cl, gw)
    assert mc.confirm_order(ref) == mc.PAID  # what the notification receiver does
    gets = gw["gets"]
    r = cl.get(RETURN, {"order": ref, "resultIndicator": "ind123"})
    assert r.json()["data"]["state"] == "verified"
    assert gw["gets"] == gets  # already paid: no second gateway call, no second grant
    assert Order.objects.get(reference=ref).status == Order.Status.PAID
    assert Payment.objects.filter(order__reference=ref, status=Payment.Status.SUCCEEDED).count() == 1
    assert WebhookEvent.objects.count() == 0


def test_return_gateway_down_is_502_and_blocked_for_non_test_users(pkg, gw, monkeypatch):
    _u, cl = _client("staff@example.test")
    _data, ref = _start(cl, gw)
    monkeypatch.setattr(c.requests, "get", lambda *a, **k: (_ for _ in ()).throw(c.requests.RequestException("x")))
    assert cl.get(RETURN, {"order": ref}).status_code == 502
    _o, other = _client("other@example.test")
    r = other.get(RETURN, {"order": ref})
    assert r.status_code == 503 and r.json()["errors"]["code"] == "payments_disabled"


def test_availability_follows_switch_payments_and_test_list(settings):
    _u, staff = _client("staff@example.test")
    _o, other = _client("other@example.test")
    assert staff.get(AVAILABLE).json()["data"]["available"] is True
    assert other.get(AVAILABLE).json()["data"]["available"] is False
    settings.PAYMENTS_TEST_USERS = []
    assert other.get(AVAILABLE).json()["data"]["available"] is True
    _flag(False)
    assert other.get(AVAILABLE).json()["data"]["available"] is False
    _flag(True)
    settings.PAYMENTS_ENABLED = False
    assert staff.get(AVAILABLE).json()["data"]["available"] is False
    assert APIClient().get(AVAILABLE).status_code in (401, 403)

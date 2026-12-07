"""MPGS notification receiver. Retrieve Order is mocked: no network call is made."""
import json

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.payments.models import FinancialAuditLog, Order, Package, Payment, WebhookEvent
from apps.payments.providers import mpgs_client as c

User = get_user_model()
pytestmark = pytest.mark.django_db

URL = "/api/v1/payments/webhooks/mpgs/"
SECRET = "test-notification-secret"


class FakeResp:
    status_code = 200

    def __init__(self, data):
        self._d = data

    def json(self):
        return self._d


@pytest.fixture
def order():
    user = User.objects.create_user(email="wh@test.com", password="pw12345x")
    pkg = Package.objects.create(name="Pro", slug="pro", price_amount=25000, currency="EGP")
    o = Order.objects.create(user=user, package=pkg, subtotal=25000, total=25000,
                             currency="EGP", status=Order.Status.PENDING)
    Payment.objects.create(order=o, amount=25000, currency="EGP", provider="alexbank",
                           status=Payment.Status.PENDING, provider_reference=o.reference)
    return o


@pytest.fixture
def gw(monkeypatch, settings, order):
    settings.MPGS_MERCHANT_ID = "TESTMERCH"
    settings.MPGS_API_PASSWORD = "pw-test"
    settings.MPGS_BASE_URL = "https://gw.example.test"
    settings.MPGS_WEBHOOK_SECRET = SECRET
    state = {"calls": [], "raise": None, "data": {
        "id": order.reference, "result": "SUCCESS", "status": "CAPTURED",
        "totalCapturedAmount": "250.00", "currency": "EGP"}}

    def fake_get(url, **kw):
        state["calls"].append(url)
        if state["raise"]:
            raise state["raise"]
        return FakeResp(state["data"])
    monkeypatch.setattr(c.requests, "get", fake_get)
    return state


def post(order_ref, nid="n-1", secret=SECRET, body=None):
    headers = {}
    if secret is not None:
        headers["HTTP_X_NOTIFICATION_SECRET"] = secret
    if nid is not None:
        headers["HTTP_X_NOTIFICATION_ID"] = nid
    payload = body if body is not None else {"order": {"id": order_ref, "totalCapturedAmount": 1}}
    return APIClient(enforce_csrf_checks=True).post(
        URL, data=json.dumps(payload), content_type="application/json", **headers)


def test_bad_or_missing_secret_is_401_with_audit_and_no_gateway_call(order, gw):
    assert post(order.reference, secret="wrong").status_code == 401
    assert post(order.reference, secret=None).status_code == 401
    assert FinancialAuditLog.objects.filter(action="webhook.rejected").count() == 2
    assert not any("wrong" in json.dumps(r.context) for r in FinancialAuditLog.objects.all())
    assert gw["calls"] == [] and WebhookEvent.objects.count() == 0


def test_no_configured_secret_rejects_everything(order, gw, settings):
    settings.MPGS_WEBHOOK_SECRET = ""
    assert post(order.reference, secret="").status_code == 401


def test_paid_notification_confirms_once_and_duplicate_id_is_a_noop(order, gw):
    assert post(order.reference).status_code == 200
    order.refresh_from_db()
    assert order.status == Order.Status.PAID
    assert post(order.reference).status_code == 200
    assert len(gw["calls"]) == 1
    assert WebhookEvent.objects.filter(provider="mpgs").count() == 1


def test_body_amount_is_ignored_gateway_decides(order, gw):
    gw["data"] = {**gw["data"], "totalCapturedAmount": "1.00"}
    body = {"order": {"id": order.reference, "totalCapturedAmount": "250.00", "status": "CAPTURED"},
            "result": "SUCCESS"}
    assert post(order.reference, body=body).status_code == 200
    order.refresh_from_db()
    assert order.status != Order.Status.PAID  # gateway says 1.00 captured: sent to review, not paid


def test_unknown_order_is_200(order, gw):
    assert post("C-ORD-20260101-ZZZZZZZZ", nid="n-x").status_code == 200
    assert gw["calls"] == []


def test_payments_off_records_only(order, gw, settings):
    settings.PAYMENTS_ENABLED = False
    assert post(order.reference).status_code == 200
    order.refresh_from_db()
    assert order.status == Order.Status.PENDING and gw["calls"] == []
    assert WebhookEvent.objects.get(provider="mpgs").status == WebhookEvent.Status.IGNORED


def test_gateway_unreachable_is_503_and_same_id_is_retried(order, gw):
    gw["raise"] = c.requests.ConnectionError("down")
    assert post(order.reference).status_code == 503
    assert WebhookEvent.objects.get(provider="mpgs").status == WebhookEvent.Status.FAILED
    gw["raise"] = None
    assert post(order.reference).status_code == 200
    order.refresh_from_db()
    assert order.status == Order.Status.PAID


def test_not_json_is_400(order, gw):
    r = APIClient().post(URL, data="not json", content_type="application/json",
                         HTTP_X_NOTIFICATION_SECRET=SECRET)
    assert r.status_code == 400


def test_per_ip_throttle(order, gw, settings):
    settings.MPGS_WEBHOOK_THROTTLE_RATE = "2/min"
    codes = [post(order.reference, nid=f"t-{i}").status_code for i in range(3)]
    assert codes[-1] == 429

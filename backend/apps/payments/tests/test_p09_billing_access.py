"""P09: nobody reads another user's order, invoice or receipt; staff need the finance permission;
every pay endpoint answers 503 payments_disabled while PAYMENTS_ENABLED is off."""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.core.models import AdminRoleAssignment
from apps.payments import services
from apps.payments.models import Package, Payment, PricingSetting

pytestmark = pytest.mark.django_db
User = get_user_model()


def _paid(email):
    PricingSetting.objects.filter(key="vat").delete()  # payments 0009 seeds VAT; these totals are VAT-free
    user = User.objects.create_user(email=email, password="x")
    pkg = Package.objects.create(name="Pro", slug=f"pro-{email}", price_amount=10000)
    order = services.create_order(user=user, package=pkg)
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP", provider="", status="pending")
    services.mark_order_paid(order=order, payment=pay)
    return user, order, pay


def _client(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


def test_owner_reads_own_order_and_invoice_and_receipt_data():
    user, order, _pay = _paid("own@example.com")
    c = _client(user)
    assert c.get(f"/api/v1/payments/orders/{order.reference}/").status_code == 200
    rows = c.get("/api/v1/payments/invoices/").json()["data"]
    assert len(rows) == 1 and rows[0]["order"] == order.reference and rows[0]["total"] == 10000
    one = c.get(f"/api/v1/payments/invoices/{rows[0]['reference']}/")
    assert one.status_code == 200 and one.json()["data"]["items"][0]["amount"] == 10000


def test_another_user_gets_404_for_order_invoice_and_receipt():
    _owner, order, _pay = _paid("victim@example.com")
    inv_ref = order.invoices.get().reference
    other = _client(User.objects.create_user(email="snoop@example.com", password="x"))
    assert other.get(f"/api/v1/payments/orders/{order.reference}/").status_code == 404
    assert other.get(f"/api/v1/payments/invoices/{inv_ref}/").status_code == 404
    assert other.get("/api/v1/payments/invoices/").json()["data"] == []
    assert other.get("/api/v1/payments/transactions/").json()["data"] == []
    # an unknown reference looks exactly the same
    assert other.get("/api/v1/payments/invoices/NOPE/").status_code == 404


def test_anonymous_is_refused():
    _owner, order, _pay = _paid("anon@example.com")
    c = APIClient()
    for url in (f"/api/v1/payments/orders/{order.reference}/", "/api/v1/payments/invoices/",
                f"/api/v1/payments/invoices/{order.invoices.get().reference}/"):
        assert c.get(url).status_code in (401, 403)


ADMIN_URLS = [
    "/api/v1/payments/admin/overview/",
    "/api/v1/payments/admin/finance-metrics/",
    "/api/v1/payments/admin/transactions/",
    "/api/v1/payments/admin/transactions/{ref}/timeline/",
]


def test_staff_without_the_finance_permission_get_403():
    _owner, order, pay = _paid("fin@example.com")
    staff = User.objects.create_user(email="qa@example.com", password="x", role="jobseeker")
    AdminRoleAssignment.objects.create(user=staff, role="qa_operator")  # system.health, reports.view, jobs.moderate
    c = _client(staff)
    for url in ADMIN_URLS:
        assert c.get(url.format(ref=pay.reference)).status_code == 403, url


def test_staff_with_the_finance_permission_get_200():
    _owner, _order, pay = _paid("fin2@example.com")
    staff = User.objects.create_user(email="pm@example.com", password="x", role="jobseeker")
    AdminRoleAssignment.objects.create(user=staff, role="pricing_manager")  # includes finance.view
    c = _client(staff)
    for url in ADMIN_URLS:
        assert c.get(url.format(ref=pay.reference)).status_code == 200, url


PAY_ENDPOINTS = [
    ("/api/v1/payments/checkout/", {"package": "x"}),
    ("/api/v1/payments/addons/", {"addon": "x"}),
    ("/api/v1/payments/mpgs/session/", {"order": "x"}),
]


@pytest.mark.parametrize("url,body", PAY_ENDPOINTS)
def test_every_pay_endpoint_says_503_when_payments_are_off(settings, url, body):
    settings.PAYMENTS_ENABLED = False
    r = _client(User.objects.create_user(email="off@example.com", password="x")).post(url, body, format="json")
    assert r.status_code == 503
    errors = r.json()["errors"]
    code = errors["code"] if "code" in errors else errors["errors"]["code"]
    assert code == "payments_disabled"
    assert Payment.objects.count() == 0

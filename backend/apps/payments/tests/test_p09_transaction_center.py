"""P09: transaction timeline, source column and finance metrics (admin only, real rows)."""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.payments import analytics, services
from apps.payments.models import Coupon, Package, Payment, Plan, PlanPrice, Subscription

pytestmark = pytest.mark.django_db
User = get_user_model()


@pytest.fixture
def admin_client():
    u = User.objects.create_user(email="adm@example.com", password="x", role="admin")
    c = APIClient()
    c.force_authenticate(user=u)
    return c


def _paid(email="b@example.com", coupon=None):
    user = User.objects.create_user(email=email, password="x")
    pkg = Package.objects.create(name="Pro", slug=f"pro-{email}", price_amount=10000, interval="month")
    order = services.create_order(user=user, package=pkg, coupon=coupon)
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP", provider="", status="pending")
    services.mark_order_paid(order=order, payment=pay)
    return order, pay


def test_timeline_lists_the_real_steps_in_order(admin_client):
    order, pay = _paid()
    r = admin_client.get(f"/api/v1/payments/admin/transactions/{pay.reference}/timeline/")
    assert r.status_code == 200
    events = r.json()["data"]["events"]
    kinds = [e["kind"] for e in events]
    assert kinds[0] == "order" and {"payment", "ledger", "invoice", "audit"} <= set(kinds)
    assert [e["at"] for e in events] == sorted(e["at"] for e in events)
    assert admin_client.get(f"/api/v1/payments/admin/transactions/{order.reference}/timeline/").status_code == 200
    assert admin_client.get("/api/v1/payments/admin/transactions/NOPE/timeline/").status_code == 404


def test_timeline_and_metrics_refuse_non_admins():
    u = User.objects.create_user(email="j@example.com", password="x", role="jobseeker")
    c = APIClient()
    c.force_authenticate(user=u)
    assert c.get("/api/v1/payments/admin/transactions/x/timeline/").status_code == 403
    assert c.get("/api/v1/payments/admin/finance-metrics/").status_code == 403


def test_transactions_list_has_source_code_and_coupon(admin_client):
    coupon = Coupon.objects.create(code="SAVE10", discount_type="percent", value=10)
    _paid(coupon=coupon)
    row = admin_client.get("/api/v1/payments/admin/transactions/").json()["data"][0]
    assert row["source_code"] == row["platform"] and row["billing_kind"] == "month" and row["coupon_code"] == "SAVE10"


def test_metrics_revenue_funnel_mrr_churn(admin_client):
    _paid("m1@example.com")
    _paid("m2@example.com")
    plan = Plan.objects.create(slug="mp", name_en="M", name_ar="م", audience="individual")
    yearly = PlanPrice.objects.create(plan=plan, interval="year", amount=120000, currency="EGP", version=1, is_active=True)
    Subscription.objects.create(subject_type="user", subject_id="1", plan=plan, price=yearly, status="active")
    Subscription.objects.create(subject_type="user", subject_id="2", plan=plan, status="active")  # no price
    m = admin_client.get("/api/v1/payments/admin/finance-metrics/").json()["data"]
    assert m["revenue"]["gross"] == 20000 and m["revenue"]["net"] == 20000
    assert m["mrr"] == {"amount": 10000, "active_subscriptions": 2, "unpriced_subscriptions": 1}
    assert m["arpu"] == 10000
    assert [f["stage"] for f in m["funnel"]] == ["pricing_viewed", "orders_created", "payment_started", "paid"]
    assert m["funnel"][3]["count"] == 2 and m["conversion_percent"] == 100.0


def test_metrics_empty_is_zero_not_error():
    m = analytics.finance_metrics()
    assert m["revenue"]["net"] == 0 and m["churn"]["rate_percent"] == 0.0 and m["conversion_percent"] == 0.0

"""P09 finance admin: reconciliation of orders, payments, ledger, refunds and grants; two-person refunds above a
threshold; the revenue tile builder for the console home."""
import csv
import io
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core.models import AdminNotification, FeatureFlag
from apps.payments import analytics, reconciliation, services
from apps.payments.models import (AddonPurchase, FinancialAuditLog, LedgerEntry, Order, Package, Payment, Plan,
                                  PlanPrice, PricingSetting, Refund, RefundRequest, Subscription)

pytestmark = pytest.mark.django_db
User = get_user_model()


def _paid(email, *, plan=True, amount=10000):
    user = User.objects.create_user(email=email, password="x", first_name="Private", last_name="Name")
    pkg = Package.objects.create(name="Pro", slug=f"pkg-{email}", price_amount=amount, interval="month")
    if plan:
        p = Plan.objects.create(slug=f"plan-{email}", name_en="Pro", name_ar="برو", audience="individual")
        PlanPrice.objects.create(plan=p, package=pkg, interval="month", amount=amount, version=1, is_active=True)
    order = services.create_order(user=user, package=pkg)
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP", provider="", status="pending")
    services.mark_order_paid(order=order, payment=pay)
    pay.refresh_from_db(); order.refresh_from_db()
    return user, order, pay


def _admin(email="adm@example.com"):
    u = User.objects.create_user(email=email, password="x", role="admin")
    c = APIClient()
    c.force_authenticate(user=u)
    return u, c


def _types(report):
    return report["counts"]


def test_clean_books_have_no_mismatch():
    _paid("ok@example.com")
    r = analytics.reconcile()
    assert r["exception_count"] == 0 and r["counts"] == {}


def test_paid_but_no_grant_and_grant_but_not_paid():
    _u, order, _pay = _paid("a@example.com")
    Subscription.objects.filter(order=order).delete()  # paid, nothing switched on
    _u2, order2, _p2 = _paid("b@example.com")
    Order.objects.filter(pk=order2.pk).update(status=Order.Status.CANCELLED)  # live subscription, order not paid
    r = analytics.reconcile()
    assert r["counts"].get("paid_no_grant") == 1 and r["counts"].get("grant_not_paid") == 1
    no_grant = next(e for e in r["exceptions"] if e["type"] == "paid_no_grant")
    assert no_grant["order"] == order.reference and no_grant["user_id"] == order.user_id


def test_addon_grant_on_an_unpaid_order_is_flagged():
    user = User.objects.create_user(email="ad@example.com", password="x")
    pkg = Package.objects.create(name="Pack", slug="addon-x", price_amount=500)
    order = services.create_order(user=user, package=pkg)
    AddonPurchase.objects.create(subject_type="user", subject_id=str(user.pk), package=pkg,
                                 grants_json={"voice_interviews": 5}, order=order)
    assert analytics.reconcile()["counts"].get("grant_not_paid") == 1


def test_ledger_not_zero_sum_and_refund_over_paid():
    _u, _order, pay = _paid("l@example.com")
    entry = LedgerEntry.objects.filter(transaction=pay.ledger_transaction).first()
    LedgerEntry.objects.filter(pk=entry.pk).update(amount=entry.amount + 1)  # bypasses the immutability guard
    Refund.objects.create(payment=pay, amount=pay.amount + 500, currency="EGP", status="succeeded")
    r = analytics.reconcile()
    assert r["counts"].get("ledger_not_zero_sum") == 1 and r["counts"].get("refund_over_paid") == 1


def test_admin_view_has_counts_and_is_audited():
    _u, order, _pay = _paid("v@example.com")
    Subscription.objects.filter(order=order).delete()
    admin, c = _admin()
    data = c.get("/api/v1/payments/admin/reconciliation/").json()["data"]
    assert data["counts"] == {"paid_no_grant": 1} and data["daily_job_on"] is False
    assert "all_exceptions" not in data
    assert FinancialAuditLog.objects.filter(action="reconciliation.viewed", actor=admin).exists()


def test_csv_export_has_ids_only_and_is_audited():
    user, order, _pay = _paid("csv@example.com")
    Subscription.objects.filter(order=order).delete()
    admin, c = _admin("adm2@example.com")
    with mock.patch("apps.accounts.mfa.RequiresStepUp.has_permission", return_value=True):
        r = c.get("/api/v1/payments/admin/reconciliation/export/")
    assert r.status_code == 200 and r["Content-Type"].startswith("text/csv")
    body = r.content.decode()
    rows = list(csv.reader(io.StringIO(body)))
    assert rows[0] == list(analytics.EXPORT_COLUMNS)
    assert rows[1][0] == "paid_no_grant" and rows[1][1] == order.reference and rows[1][6] == str(user.pk)
    assert user.email not in body and "Private" not in body
    assert FinancialAuditLog.objects.filter(action="reconciliation.exported", actor=admin).exists()


def test_export_refused_for_staff_without_finance_permission():
    from apps.core.models import AdminRoleAssignment

    staff = User.objects.create_user(email="qa@example.com", password="x")
    AdminRoleAssignment.objects.create(user=staff, role="qa_operator")
    c = APIClient()
    c.force_authenticate(user=staff)
    assert c.get("/api/v1/payments/admin/reconciliation/export/").status_code == 403


def test_daily_job_uses_the_new_checks(settings):
    settings.PAYMENTS_ENABLED = True
    FeatureFlag.objects.update_or_create(key=reconciliation.RECONCILIATION_FLAG, defaults={"label": "x", "is_enabled": True})
    cache.clear()
    _u, order, _pay = _paid("d@example.com")
    Subscription.objects.filter(order=order).delete()
    with mock.patch.object(reconciliation, "gateway_exceptions", return_value=[]):
        out = reconciliation.run_daily()
    assert out["exception_count"] == 1
    assert AdminNotification.objects.get(dedupe_key="payments:reconciliation:mismatch").severity == "critical"


# ── two-person refunds ───────────────────────────────────────────────────────

def _threshold(n):
    PricingSetting.objects.update_or_create(key="refund_approval", defaults={"value_json": {"threshold_minor": n}})


def test_default_threshold_means_every_refund_needs_two_people():
    assert services.refund_approval_threshold() == 0 and services.refund_needs_second_approver(1)


def test_above_the_threshold_a_direct_refund_becomes_a_request():
    _threshold(5000)
    _u, _o, pay = _paid("t@example.com")
    admin, c = _admin("maker@example.com")
    with mock.patch("apps.accounts.mfa.RequiresStepUp.has_permission", return_value=True):
        r = c.post("/api/v1/payments/admin/refund/", {"payment_reference": pay.reference, "amount": 6000,
                                                       "reason": "unhappy"}, format="json")
    assert r.status_code == 202 and r.json()["data"]["approval_required"] is True
    assert Refund.objects.count() == 0 and RefundRequest.objects.get().requested_by == admin
    req = RefundRequest.objects.get()
    with pytest.raises(ValueError):  # the same person cannot approve their own request
        services.approve_refund_request(refund_request=req, approver=admin)
    with mock.patch("apps.accounts.mfa.RequiresStepUp.has_permission", return_value=True):
        own = c.post(f"/api/v1/payments/admin/refund-requests/{req.reference}/decide/", {"decision": "approve"},
                     format="json")
    assert own.status_code == 400 and Refund.objects.count() == 0
    checker, c2 = _admin("checker@example.com")
    with mock.patch("apps.accounts.mfa.RequiresStepUp.has_permission", return_value=True):
        ok = c2.post(f"/api/v1/payments/admin/refund-requests/{req.reference}/decide/", {"decision": "approve"},
                     format="json")
    assert ok.status_code == 200 and Refund.objects.get().amount == 6000
    req.refresh_from_db()
    assert req.approved_by == checker and req.requested_by != req.approved_by


def test_at_or_below_the_threshold_one_staff_member_may_refund():
    _threshold(5000)
    _u, _o, pay = _paid("s@example.com")
    _admin_user, c = _admin("solo@example.com")
    with mock.patch("apps.accounts.mfa.RequiresStepUp.has_permission", return_value=True):
        r = c.post("/api/v1/payments/admin/refund/", {"payment_reference": pay.reference, "amount": 5000,
                                                       "reason": "small"}, format="json")
    assert r.status_code == 200 and Refund.objects.get().amount == 5000 and RefundRequest.objects.count() == 0


def test_full_refund_without_amount_is_checked_against_the_remaining_amount():
    _threshold(5000)
    _u, _o, pay = _paid("f@example.com")  # 10000 paid, so no amount means 10000 > threshold
    _admin_user, c = _admin("full@example.com")
    with mock.patch("apps.accounts.mfa.RequiresStepUp.has_permission", return_value=True):
        r = c.post("/api/v1/payments/admin/refund/", {"payment_reference": pay.reference, "reason": "all"},
                   format="json")
    assert r.status_code == 202 and RefundRequest.objects.get().amount == 10000


# ── home tile ────────────────────────────────────────────────────────────────

def test_home_revenue_tile_real_numbers(settings):
    _paid("h1@example.com")
    _paid("h2@example.com")
    tile = analytics.home_revenue_tile()
    assert analytics.HOME_TILE_PERMISSION == "finance.view"
    assert tile["net_30d"] == 20000 and tile["paid_orders_30d"] == 2 and tile["mrr"] == 20000
    assert tile["currency"] == "EGP" and tile["payments_enabled"] is settings.PAYMENTS_ENABLED
    assert tile["reconciliation_alert_open"] is False

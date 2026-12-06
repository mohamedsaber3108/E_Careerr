"""P09: daily reconciliation with a critical alert, renewal reminders, Celery beat entries."""
from datetime import timedelta
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone

from apps.core.models import AdminNotification, FeatureFlag
from apps.payments import reconciliation, services
from apps.payments.models import FinancialAuditLog, Order, Package, Payment, Plan, Subscription

pytestmark = pytest.mark.django_db
User = get_user_model()


def _on(key):
    FeatureFlag.objects.update_or_create(key=key, defaults={"label": "x", "is_enabled": True})
    cache.clear()


def _paid_order():
    user = User.objects.create_user(email="r@example.com", password="x")
    pkg = Package.objects.create(name="P", slug="p-rec", price_amount=1000)
    order = services.create_order(user=user, package=pkg)
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP", provider="", status="pending")
    services.mark_order_paid(order=order, payment=pay)
    return order, pay


def test_beat_has_both_jobs():
    from config.celery import app

    tasks = {v["task"] for v in app.conf.beat_schedule.values()}
    assert {"apps.payments.tasks.reconcile_daily", "apps.payments.tasks.send_renewal_reminders"} <= tasks


def test_reconcile_is_off_by_default(settings):
    settings.PAYMENTS_ENABLED = True
    assert reconciliation.run_daily() is None
    settings.PAYMENTS_ENABLED = False
    _on(reconciliation.RECONCILIATION_FLAG)
    assert reconciliation.run_daily() is None


def test_clean_books_raise_no_alert(settings):
    settings.PAYMENTS_ENABLED = True
    _on(reconciliation.RECONCILIATION_FLAG)
    _paid_order()
    with mock.patch.object(reconciliation, "gateway_exceptions", return_value=[]):
        out = reconciliation.run_daily()
    assert out["exception_count"] == 0
    assert not AdminNotification.objects.filter(dedupe_key="payments:reconciliation:mismatch").exists()


def test_mismatch_raises_one_critical_alert(settings):
    settings.PAYMENTS_ENABLED = True
    _on(reconciliation.RECONCILIATION_FLAG)
    _order, pay = _paid_order()
    pay.ledger_transaction = None
    pay.save(update_fields=["ledger_transaction"])
    with mock.patch.object(reconciliation, "gateway_exceptions", return_value=[]):
        reconciliation.run_daily()
        reconciliation.run_daily()
    rows = AdminNotification.objects.filter(dedupe_key="payments:reconciliation:mismatch")
    assert rows.count() == 1 and rows.first().severity == "critical" and rows.first().count == 2


def test_gateway_mismatch_counts(settings):
    settings.PAYMENTS_ENABLED = True
    _on(reconciliation.RECONCILIATION_FLAG)
    _paid_order()
    gw = [{"type": "gateway_amount_mismatch", "order": "x", "detail": "d"}]
    with mock.patch.object(reconciliation, "gateway_exceptions", return_value=gw):
        out = reconciliation.run_daily()
    assert out["exception_count"] == 1 and out["gateway_exceptions"] == 1
    assert AdminNotification.objects.get(dedupe_key="payments:reconciliation:mismatch").severity == "critical"


def _sub(days_left, **kw):
    user = User.objects.create_user(email=f"s{days_left}@example.com", password="x")
    plan = Plan.objects.create(slug=f"pl-{days_left}", name_en="Pro", name_ar="برو", audience="individual")
    now = timezone.now()
    return Subscription.objects.create(
        subject_type="user", subject_id=str(user.pk), plan=plan, status="active",
        current_period_end=now + timedelta(days=days_left, hours=-1), **kw)


def test_reminder_sent_once_on_the_reminder_day(settings):
    settings.PAYMENTS_ENABLED = True
    _on(reconciliation.REMINDER_FLAG)
    _sub(7)
    _sub(5)  # not a reminder day
    with mock.patch("apps.emails.service.EmailService.send_email", return_value=(True, "t")) as send:
        assert reconciliation.send_renewal_reminders() == 1
        assert reconciliation.send_renewal_reminders() == 0
    assert send.call_count == 1
    assert FinancialAuditLog.objects.filter(action="renewal.reminder").count() == 1


def test_no_reminder_when_cancelling_or_switched_off(settings):
    settings.PAYMENTS_ENABLED = True
    _sub(7, cancel_at_period_end=True)
    with mock.patch("apps.emails.service.EmailService.send_email", return_value=(True, "t")) as send:
        assert reconciliation.send_renewal_reminders() == 0  # switch off
        _on(reconciliation.REMINDER_FLAG)
        assert reconciliation.send_renewal_reminders() == 0  # cancelling
        send.assert_not_called()

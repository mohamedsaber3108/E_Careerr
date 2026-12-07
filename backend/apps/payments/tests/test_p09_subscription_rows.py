"""P09: a paid plan order creates or extends the catalogue Subscription (MRR/churn read these), legacy rows stay."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.core.models import SubscriptionPlan, UserSubscription
from apps.payments import analytics, services
from apps.payments.models import Package, Payment, Plan, PlanPrice, Subscription

pytestmark = pytest.mark.django_db
User = get_user_model()


def _setup(interval="month", legacy=False):
    user = User.objects.create_user(email="sub@example.com", password="x")
    plan = Plan.objects.create(slug="pro-p09", name_en="Pro", name_ar="برو", audience="individual")
    pkg = Package.objects.create(name="Pro", slug="pro-pkg", price_amount=10000, interval=interval)
    if legacy:
        pkg.entitlement_plan = SubscriptionPlan.objects.create(name="legacy-pro")
        pkg.save()
    price = PlanPrice.objects.create(plan=plan, package=pkg, interval=interval, amount=10000, version=1,
                                     is_active=True)
    return user, plan, pkg, price


def _pay(user, pkg):
    order = services.create_order(user=user, package=pkg)
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP", provider="", status="pending")
    services.mark_order_paid(order=order, payment=pay)
    return order, pay


def test_paid_order_creates_subscription_and_keeps_legacy_row():
    user, plan, pkg, price = _setup(legacy=True)
    order, _ = _pay(user, pkg)
    sub = Subscription.objects.get(subject_id=str(user.pk))
    assert sub.plan == plan and sub.price == price and sub.order == order and sub.status == "active"
    assert 27 <= (sub.current_period_end - sub.current_period_start).days <= 31
    assert UserSubscription.objects.filter(user=user).exists()


def test_renewal_extends_from_the_period_end_and_is_idempotent():
    user, plan, pkg, _price = _setup()
    _pay(user, pkg)
    sub = Subscription.objects.get()
    end1 = sub.current_period_end
    order2, pay2 = _pay(user, pkg)
    sub.refresh_from_db()
    assert Subscription.objects.count() == 1
    assert (sub.current_period_end - end1).days in (28, 29, 30, 31)
    services.mark_order_paid(order=order2, payment=pay2)  # repeat call: no second extension
    sub.refresh_from_db()
    assert (sub.current_period_end - end1).days in (28, 29, 30, 31)


def test_expired_subscription_restarts_from_now():
    user, plan, pkg, _price = _setup()
    _pay(user, pkg)
    Subscription.objects.update(current_period_end=timezone.now() - timedelta(days=40))
    _pay(user, pkg)
    sub = Subscription.objects.get()
    assert sub.current_period_end > timezone.now() + timedelta(days=25)


def test_package_without_a_plan_price_makes_no_row():
    user = User.objects.create_user(email="n@example.com", password="x")
    pkg = Package.objects.create(name="Legacy", slug="legacy-pkg", price_amount=500)
    _pay(user, pkg)
    assert Subscription.objects.count() == 0


def test_full_refund_cancels_the_row():
    user, _plan, pkg, _price = _setup()
    _order, pay = _pay(user, pkg)
    services.refund_payment(payment=pay, reason="test")
    assert Subscription.objects.get().status == "cancelled"


def test_mrr_is_real_after_a_payment():
    user, _plan, pkg, _price = _setup()
    _pay(user, pkg)
    assert analytics.finance_metrics()["mrr"]["amount"] == 10000

"""Spec 07 task 7: coupon and promotion rules, price preview, reservation, checkout wiring."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag
from apps.payments import promotions, services
from apps.payments.models import (Coupon, CouponRedemption, Order, Package, Payment, Plan, PlanPrice, Promotion,
                                  PromotionRedemption, StudentVerification)

User = get_user_model()
pytestmark = pytest.mark.django_db


def _reason(response):
    """The refusal reason, whether or not the global error renderer nested the body once more."""
    errors = response.json()["errors"]
    return errors["errors"]["reason"] if "errors" in errors else errors["reason"]


def _flag(on=True):
    FeatureFlag.objects.update_or_create(key=promotions.FLAG, defaults={"label": "Promotions", "is_enabled": on})
    cache.clear()


@pytest.fixture
def user():
    return User.objects.create_user(email="promo@example.test", password=None, role="jobseeker")


@pytest.fixture
def other():
    return User.objects.create_user(email="promo2@example.test", password=None, role="jobseeker")


@pytest.fixture
def pro():
    plan = Plan.objects.create(slug="individual-pro", name_en="Pro", audience="individual")
    pkg = Package.objects.create(name="Pro monthly", slug="individual-pro-monthly", audience="individual",
                                 price_amount=10000, interval="month")
    PlanPrice.objects.create(plan=plan, package=pkg, interval="month", amount=10000)
    return pkg


def _coupon(code="C", **kw):
    return Coupon.objects.create(code=code, discount_type="percent", value=kw.pop("value", 20), **kw)


def _problem(coupon, user, pkg):
    return promotions.coupon_problem(coupon, user, pkg, int(pkg.price_amount))


def test_a_plain_coupon_passes_and_preview_shows_the_final_price(user, pro):
    _coupon("TWENTY")
    q = promotions.quote(user, pro, "twenty")
    assert q.ok and q.discount == 2000 and q.total == 8000 and q.as_dict()["coupon"] == "TWENTY"


@pytest.mark.parametrize("kwargs,reason", [
    ({"active": False}, "inactive"),
    ({"start_at": timezone.now() + timedelta(days=1)}, "not_started"),
    ({"expires_at": timezone.now() - timedelta(days=1)}, "expired"),
    ({"audience": "employer"}, "audience"),
    ({"min_amount": 20000}, "min_amount"),
])
def test_coupon_rules_refuse_with_a_reason(user, pro, kwargs, reason):
    c = _coupon(**kwargs)
    assert _problem(c, user, pro) == reason
    assert promotions.quote(user, pro, "C").reason == reason


def test_unknown_code_and_package_restriction(user, pro):
    assert promotions.quote(user, pro, "NOPE").reason == "unknown"
    c = _coupon()
    c.packages.add(Package.objects.create(name="Other", slug="other", audience="individual", price_amount=500))
    assert _problem(c, user, pro) == "package"
    c.packages.add(pro)
    assert _problem(c, user, pro) is None


def test_first_purchase_only(user, pro):
    c = _coupon(first_purchase_only=True)
    assert _problem(c, user, pro) is None
    Order.objects.create(user=user, package=pro, status="paid", subtotal=1, total=1)
    assert _problem(c, user, pro) == "first_purchase_only"


def test_total_and_per_user_limits_reserve_at_order_creation(user, other, pro):
    c = _coupon(max_redemptions=1, per_user_limit=1)
    order = promotions.create_order(user=user, package=pro, coupon_code="C")
    assert order.total == 8000 and order.discount == 2000 and order.coupon_id == c.pk
    assert CouponRedemption.objects.filter(coupon=c, order=order).count() == 1
    with pytest.raises(promotions.PromotionError) as e:
        promotions.create_order(user=other, package=pro, coupon_code="C")
    assert e.value.reason == "exhausted"
    c.max_redemptions = 5
    c.save()
    with pytest.raises(promotions.PromotionError) as e:
        promotions.create_order(user=user, package=pro, coupon_code="C")
    assert e.value.reason == "per_user_limit"


def test_an_abandoned_checkout_gives_the_use_back(user, other, pro):
    _coupon(max_redemptions=1)
    old = promotions.create_order(user=user, package=pro, coupon_code="C")
    Order.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(hours=promotions.RESERVE_HOURS + 1))
    assert promotions.create_order(user=other, package=pro, coupon_code="C").discount == 2000
    Order.objects.filter(pk=old.pk).update(status="failed")


def test_a_paid_use_never_expires(user, other, pro):
    _coupon(max_redemptions=1)
    old = promotions.create_order(user=user, package=pro, coupon_code="C")
    Order.objects.filter(pk=old.pk).update(status="paid", created_at=timezone.now() - timedelta(days=30))
    with pytest.raises(promotions.PromotionError):
        promotions.create_order(user=other, package=pro, coupon_code="C")


def test_stacking_default_is_the_single_best_discount(user, pro):
    _coupon("C", value=20)
    Promotion.objects.create(code="P", kind="percent", value=30, is_active=True)
    q = promotions.quote(user, pro, "C")
    assert q.promotion and not q.coupon and q.discount == 3000
    assert "coupon_not_applied_better_promotion" in q.notes
    Promotion.objects.update(value=10)
    q = promotions.quote(user, pro, "C")
    assert q.coupon and not q.promotion and q.discount == 2000


def test_a_stackable_coupon_applies_after_the_promotion(user, pro):
    _coupon("C", value=20, stackable=True)
    Promotion.objects.create(code="P", kind="percent", value=50, is_active=True)
    q = promotions.quote(user, pro, "C")
    assert q.promotion_discount == 5000 and q.coupon_discount == 1000 and q.total == 4000


def test_promotions_are_inactive_by_default_and_apply_nothing(user, pro):
    p = Promotion.objects.create(code="LAUNCH", kind="percent", value=50)
    assert p.is_active is False
    assert promotions.quote(user, pro).discount == 0


def test_promotion_rules_plan_audience_window_budget_and_limits(user, other, pro):
    p = Promotion.objects.create(code="P", kind="fixed", value=3000, is_active=True,
                                 plan=Plan.objects.get(slug="individual-pro"), audience="individual",
                                 max_redemptions=2, per_user_limit=1, budget_cap=4000)
    assert promotions.quote(user, pro).promotion == p
    order = promotions.create_order(user=user, package=pro)
    assert order.discount == 3000 and PromotionRedemption.objects.filter(order=order).count() == 1
    assert promotions.promotion_problem(p, user, pro, 10000) == "per_user_limit"
    assert promotions.quote(other, pro).promotion_discount == 1000  # capped by what is left of the budget
    p.budget_cap = 3000
    p.save()
    assert promotions.promotion_problem(p, other, pro, 10000) == "budget_exhausted"
    p.budget_cap, p.start_at = 0, timezone.now() + timedelta(days=1)
    p.save()
    assert promotions.promotion_problem(p, other, pro, 10000) == "not_started"
    p.start_at, p.audience = None, "employer"
    p.save()
    assert promotions.promotion_problem(p, other, pro, 10000) == "audience"


def test_requirement_student_verification(user, pro):
    p = Promotion.objects.create(code="STUDENT50", kind="percent", value=50, is_active=True,
                                 requires="student_verification")
    assert promotions.promotion_problem(p, user, pro, 10000) == "requirement_not_met"
    StudentVerification.objects.create(user=user, institution="Cairo University", status="approved",
                                       expires_at=timezone.now() + timedelta(days=30))
    assert promotions.promotion_problem(p, user, pro, 10000) is None
    StudentVerification.objects.update(expires_at=timezone.now() - timedelta(days=1))
    assert promotions.promotion_problem(p, user, pro, 10000) == "requirement_not_met"


def test_unknown_requirement_never_passes(user, pro):
    p = Promotion.objects.create(code="X", kind="percent", value=50, is_active=True, requires="something_new")
    assert promotions.promotion_problem(p, user, pro, 10000) == "requirement_not_met"


def test_paying_updates_the_report_counters(user, pro):
    c = _coupon()
    p = Promotion.objects.create(code="P", kind="fixed", value=500, is_active=True)
    order = promotions.create_order(user=user, package=pro, coupon_code="C")  # coupon 2000 beats promotion 500
    pay = Payment.objects.create(order=order, amount=order.total, currency=order.currency, provider="stripe",
                                 status=Payment.Status.PROCESSING, platform_code=order.platform_code)
    services.mark_order_paid(order=order, payment=pay)
    c.refresh_from_db()
    assert c.times_redeemed == 1
    services.mark_order_paid(order=order, payment=pay)  # idempotent
    c.refresh_from_db()
    assert c.times_redeemed == 1 and p.budget_used == 0


# ── checkout wiring ─────────────────────────────────────────────────────────

@pytest.fixture
def checkout(settings, user, pro):
    settings.PAYMENTS_ENABLED = True
    FeatureFlag.objects.update_or_create(key="checkout", defaults={"label": "c", "is_enabled": True})
    cache.clear()
    client = APIClient()
    client.force_authenticate(user)
    return client


def test_checkout_refuses_a_typed_coupon_while_promotions_are_off(checkout, pro):
    _coupon()
    r = checkout.post("/api/v1/payments/checkout/", {"package": pro.slug, "coupon": "C", "provider": "stripe"},
                      format="json")
    assert r.status_code == 400 and _reason(r) == "promotions_disabled"
    assert not Order.objects.exists()


def test_checkout_with_the_switch_on_applies_and_refuses(checkout, pro):
    _flag(True)
    c = _coupon(max_redemptions=1)
    r = checkout.post("/api/v1/payments/checkout/", {"package": pro.slug, "coupon": "C", "provider": "stripe"},
                      format="json")
    assert r.status_code != 400 or _reason(r) != "coupon_refused"
    order = Order.objects.get()
    assert order.discount == 2000 and order.total == 8000 and order.coupon_id == c.pk
    r2 = checkout.post("/api/v1/payments/checkout/", {"package": pro.slug, "coupon": "C", "provider": "stripe"},
                       format="json")
    assert r2.status_code == 400 and _reason(r2) == "exhausted"


def test_preview_route_is_closed_until_the_switch_is_on(checkout, pro):
    _coupon()
    assert checkout.post("/api/v1/payments/promotions/preview/", {"package": pro.slug}, format="json").status_code == 403
    _flag(True)
    r = checkout.post("/api/v1/payments/promotions/preview/", {"package": pro.slug, "coupon": "C"}, format="json")
    assert r.status_code == 200 and r.json()["data"]["total"] == 8000
    assert Order.objects.count() == 0 and CouponRedemption.objects.count() == 0  # a preview writes nothing

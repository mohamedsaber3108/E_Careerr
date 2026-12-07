"""P09 AUDIT 12.4: a failed renewal keeps access for the grace period, then falls back to the free plan."""
from datetime import timedelta
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone

from apps.core.models import FeatureFlag
from apps.payments import entitlements as ent
from apps.payments import reconciliation as rec
from apps.payments import services
from apps.payments.models import (FinancialAuditLog, Grant, Package, Payment, Plan, PlanPrice, PricingSetting,
                                  Subscription)

pytestmark = pytest.mark.django_db
User = get_user_model()


@pytest.fixture
def world(settings):
    settings.PAYMENTS_ENABLED = True
    FeatureFlag.objects.update_or_create(key=rec.GRACE_FLAG, defaults={"label": "x", "is_enabled": True})
    cache.clear()
    free = Plan.objects.create(slug="individual-free", name_en="Free", name_ar="مجاني", audience="individual")
    pro = Plan.objects.create(slug="gp", name_en="Pro", name_ar="برو", audience="individual")
    user = User.objects.create_user(email="g@example.com", password="x")
    sub = Subscription.objects.create(
        subject_type="user", subject_id=str(user.pk), plan=pro, status="active",
        current_period_start=timezone.now() - timedelta(days=31),
        current_period_end=timezone.now() - timedelta(hours=2))
    return user, free, pro, sub


def _plan_slug(user):
    cache.clear()
    return ent.plan_for(ent.subject_of(user)).slug


def test_off_by_default_changes_nothing(world, settings):
    user, _free, _pro, sub = world
    FeatureFlag.objects.filter(key=rec.GRACE_FLAG).update(is_enabled=False)
    cache.clear()
    assert rec.process_grace() is None
    sub.refresh_from_db()
    assert sub.status == "active"
    settings.PAYMENTS_ENABLED = False
    FeatureFlag.objects.filter(key=rec.GRACE_FLAG).update(is_enabled=True)
    cache.clear()
    assert rec.process_grace() is None


def test_grace_keeps_the_plan_then_falls_back_to_free(world):
    user, _free, pro, sub = world
    assert _plan_slug(user) == "individual-free"  # the engine alone drops access at the period end
    with mock.patch("apps.emails.service.EmailService.send_email", return_value=(True, "t")) as send:
        out = rec.process_grace()
        assert rec.process_grace()["grace_started"] == 0  # idempotent
    assert out == {"grace_started": 1, "expired": 0} and send.call_count == 1
    sub.refresh_from_db()
    assert sub.status == "past_due"
    assert _plan_slug(user) == "gp"  # still Pro inside the grace window
    # three days after the period end the grace is over
    later = timezone.now() + timedelta(days=3)
    out = rec.process_grace(now=later)
    assert out["expired"] == 1
    sub.refresh_from_db()
    assert sub.status == "expired"
    Grant.objects.filter(reason="renewal grace").update(expires_at=timezone.now() - timedelta(minutes=1))
    assert _plan_slug(user) == "individual-free"
    assert FinancialAuditLog.objects.filter(action="subscription.downgraded", entity_ref=str(sub.pk)).exists()


def test_grace_length_comes_from_the_setting(world):
    user, _free, _pro, sub = world
    PricingSetting.objects.create(key="billing_grace", value_json={"days": 0})
    with mock.patch("apps.emails.service.EmailService.send_email", return_value=(True, "t")):
        out = rec.process_grace()
    assert out == {"grace_started": 0, "expired": 1}
    assert rec.grace_days() == 0


def test_cancel_at_period_end_expires_without_grace(world):
    user, _free, _pro, sub = world
    Subscription.objects.filter(pk=sub.pk).update(cancel_at_period_end=True)
    assert rec.process_grace() == {"grace_started": 0, "expired": 1}


def test_renewal_inside_grace_restores_the_plan_and_ends_the_grant(world):
    user, _free, pro, sub = world
    with mock.patch("apps.emails.service.EmailService.send_email", return_value=(True, "t")):
        rec.process_grace()
    pkg = Package.objects.create(name="Pro", slug="pro-g", price_amount=1000, interval="month")
    PlanPrice.objects.create(plan=pro, package=pkg, interval="month", amount=1000, version=1, is_active=True)
    order = services.create_order(user=user, package=pkg)
    pay = Payment.objects.create(order=order, amount=1000, currency="EGP", provider="", status="pending")
    services.mark_order_paid(order=order, payment=pay)
    sub.refresh_from_db()
    assert sub.status == "active" and sub.current_period_end > timezone.now() + timedelta(days=25)
    assert not Grant.objects.filter(reason="renewal grace", revoked_at__isnull=True).exists()
    assert _plan_slug(user) == "gp"


def test_beat_has_the_grace_job():
    from config.celery import app

    assert "apps.payments.tasks.process_renewal_grace" in {v["task"] for v in app.conf.beat_schedule.values()}

"""P09: payment funnel events. Browser reports pricing_viewed only; the server writes the other three."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.analytics.taxonomy import EVENTS, SERVER_EVENTS, TaxonomyError, validate_event
from apps.core.models import FeatureFlag
from apps.events.models import EventLog
from apps.legal.models import CookieConsent
from apps.payments import analytics, funnel, services
from apps.payments.models import Package, Payment

pytestmark = pytest.mark.django_db
User = get_user_model()


def _consent(user, analytics_on=True):
    CookieConsent.objects.create(user=user, categories={"analytics": analytics_on, "functional": True})


def _paid(user):
    pkg = Package.objects.create(name="Pro", slug="pro-f", price_amount=1000)
    order = services.create_order(user=user, package=pkg)
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP", provider="", status="pending")
    services.mark_order_paid(order=order, payment=pay)
    return order


def test_taxonomy_names_and_purposes():
    assert EVENTS["pricing_viewed"].purpose == "analytics"
    assert set(SERVER_EVENTS) == {"checkout_started", "payment_verified", "entitlement_activated"}
    assert all(s.purpose == "analytics" for s in SERVER_EVENTS.values())
    for name in SERVER_EVENTS:  # the browser can never report a server fact
        with pytest.raises(TaxonomyError):
            validate_event(name, {"package": "x"})
    validate_event("pricing_viewed", {})


def test_events_written_with_consent_and_skipped_without():
    user = User.objects.create_user(email="f@example.com", password="x")
    order = _paid(user)
    funnel.on_paid(order)
    assert EventLog.objects.count() == 0  # no consent snapshot, nothing stored
    _consent(user)
    funnel.checkout_started(order, provider="alexbank")
    funnel.on_paid(order)
    names = sorted(EventLog.objects.values_list("event_type", flat=True))
    assert names == ["checkout_started", "payment_verified"]  # no plan price: nothing was activated


def test_entitlement_activated_after_a_plan_payment():
    from apps.payments.models import Plan, PlanPrice

    user = User.objects.create_user(email="g@example.com", password="x")
    _consent(user)
    plan = Plan.objects.create(slug="fp", name_en="P", name_ar="ب", audience="individual")
    pkg = Package.objects.create(name="Pro", slug="pro-g", price_amount=1000, interval="month")
    PlanPrice.objects.create(plan=plan, package=pkg, interval="month", amount=1000, version=1, is_active=True)
    order = services.create_order(user=user, package=pkg)
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP", provider="", status="pending")
    services.mark_order_paid(order=order, payment=pay)
    funnel.on_paid(order)
    assert "entitlement_activated" in EventLog.objects.values_list("event_type", flat=True)
    ev = EventLog.objects.get(event_type="entitlement_activated")
    assert "email" not in str(ev.data)


def test_checkout_view_emits_checkout_started(settings):
    settings.PAYMENTS_ENABLED = True
    FeatureFlag.objects.update_or_create(key="checkout", defaults={"label": "x", "is_enabled": True})
    cache.clear()
    user = User.objects.create_user(email="h@example.com", password="x")
    _consent(user)
    Package.objects.create(name="Free", slug="free-h", price_amount=0)
    c = APIClient()
    c.force_authenticate(user=user)
    assert c.post("/api/v1/payments/checkout/", {"package": "free-h"}, format="json").status_code == 200
    assert EventLog.objects.filter(event_type="checkout_started", user=user).count() == 1


def test_pricing_viewed_ingest_and_funnel_stage():
    user = User.objects.create_user(email="i@example.com", password="x")
    _consent(user)
    c = APIClient()
    c.force_authenticate(user=user)
    r = c.post("/api/v1/analytics/events/", {"events": [{"name": "pricing_viewed", "properties": {}}]}, format="json")
    assert r.status_code == 202
    bad = c.post("/api/v1/analytics/events/", {"events": [{"name": "payment_verified",
                                                              "properties": {"package": "x"}}]}, format="json")
    assert bad.status_code == 400
    m = analytics.finance_metrics()
    assert m["funnel"][0] == {"stage": "pricing_viewed", "count": 1, "percent_of_previous": 100.0}

"""Cross-review majors on P02: an OFF feature switch refuses whatever enforcement says; renewals pay the grandfathered price."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.urls import reverse

from apps.core.models import FeatureFlag
from apps.payments import entitlements as ent
from apps.payments import price_schedule, promotions, services
from apps.payments.models import Package, Plan, PlanPrice, Subscription
from apps.payments.tests.gating_support import refused, seed_catalogue, switch, used

User = get_user_model()
pytestmark = pytest.mark.django_db


def _ats(client):
    return client.post(reverse("career:ats-score"), {"cv_text": "Python Django experience. Skills: SQL.",
                                                      "job_description": "Python developer"}, format="json")


def _flag(on):
    FeatureFlag.objects.update_or_create(key="ats_score", defaults={"label": "ATS", "is_enabled": on})
    cache.clear()


# ---- (1) kill switch

@pytest.mark.parametrize("enforcement", [False, True])
def test_switched_off_feature_is_refused_403_and_not_counted(auth_client, user, enforcement):
    seed_catalogue()
    switch(enforcement)
    _flag(False)
    r = _ats(auth_client)
    assert r.status_code == 403 and r.json()["errors"]["code"] == "feature_disabled"
    assert refused(r)
    assert used(user, "ats_score") == 0


@pytest.mark.parametrize("enforcement", [False, True])
def test_on_row_or_missing_row_blocks_nothing(auth_client, user, enforcement):
    seed_catalogue()
    switch(enforcement)
    assert _ats(auth_client).status_code == 200  # no row at all
    _flag(True)
    assert _ats(auth_client).status_code == 200  # explicit ON row


def test_engine_calls_refuse_a_switched_off_feature_with_enforcement_off(user):
    seed_catalogue()
    switch(False)
    _flag(False)
    for call in (lambda: ent.check(user, "ats_score"), lambda: ent.consume(user, "ats_score"),
                 lambda: ent.check_user(user, "ats_score")):
        with pytest.raises(ent.EntitlementDenied) as e:
            call()
        assert e.value.status_code == 403 and e.value.errors_payload["code"] == "feature_disabled"
    FeatureFlag.objects.update_or_create(key="career_brain", defaults={"label": "x", "is_enabled": False})
    cache.clear()
    with pytest.raises(ent.EntitlementDenied):
        ent.check_level(user, "career_brain", "basic")


# ---- (2) grandfathered renewal through checkout

def _world(amount_old=50000, amount_new=70000, grandfather=True):
    plan = Plan.objects.create(slug="individual-gf", name_en="GF", audience="individual", is_public=True)
    pkg = Package.objects.create(name="GF", slug="gf-month", price_amount=amount_new, currency="EGP",
                                 audience="individual", interval="month")
    old = PlanPrice.objects.create(plan=plan, package=pkg, interval="month", amount=amount_old, version=1,
                                   is_active=False)
    new = PlanPrice.objects.create(plan=plan, package=pkg, interval="month", amount=amount_new, version=2,
                                   is_active=False, grandfather_existing=grandfather)
    return plan, pkg, old, new


def _activate_new(old, new):
    old.is_active = True
    old.save()
    new.approved_at = old.valid_from
    new.save()
    price_schedule.activate_price(new.pk)


def test_renewal_through_checkout_pays_the_grandfathered_price(user):
    plan, pkg, old, new = _world()
    Subscription.objects.create(subject_type="user", subject_id=str(user.pk), plan=plan, price=old,
                                price_version=1, status="active")
    _activate_new(old, new)
    pkg.refresh_from_db()
    assert pkg.price_amount == 70000  # activation moved the SKU the public sees
    assert promotions.create_order(user=user, package=pkg).total == 50000  # the subscriber renews at their price
    assert services.create_order(user=user, package=pkg).total == 50000
    assert promotions.quote(user, pkg).total == 50000
    newcomer = User.objects.create_user(email="gf-new@example.test", password=None, role="jobseeker")
    assert promotions.create_order(user=newcomer, package=pkg).total == 70000  # everyone else pays the new price


def test_grandfathering_off_renews_at_the_new_price(user):
    plan, pkg, old, new = _world(grandfather=False)
    Subscription.objects.create(subject_type="user", subject_id=str(user.pk), plan=plan, price=old,
                                price_version=1, status="active")
    _activate_new(old, new)
    pkg.refresh_from_db()
    assert promotions.create_order(user=user, package=pkg).total == 70000


def test_a_cancelled_subscription_does_not_keep_the_old_price(user):
    plan, pkg, old, new = _world()
    Subscription.objects.create(subject_type="user", subject_id=str(user.pk), plan=plan, price=old,
                                price_version=1, status="cancelled")
    _activate_new(old, new)
    pkg.refresh_from_db()
    assert promotions.create_order(user=user, package=pkg).total == 70000

"""Spec 07 task 3: entitlement engine resolution, enforcement switch, counters, structured refusals."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.test import APIClient
from rest_framework.views import APIView

from apps.core.models import FeatureFlag, FeatureOverride, SubscriptionPlan, UserSubscription
from apps.payments import entitlements as ent
from apps.payments.models import (AddonPurchase, Feature, Grant, Plan, PlanFeature, Subscription,
                                  UsageCounter)

User = get_user_model()
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _enforce(on=True):
    FeatureFlag.objects.update_or_create(key=ent.ENFORCE_FLAG, defaults={"label": "x", "is_enabled": on})
    cache.clear()


@pytest.fixture
def world():
    tailor = Feature.objects.create(key="cv_tailor", type="limit", period="month", label_en="CV tailor")
    match = Feature.objects.create(key="match_explanation", type="bool", label_en="Match explanation")
    alerts = Feature.objects.create(key="job_alerts", type="enum", enum_values=["weekly", "daily", "instant"],
                                    label_en="Alerts")
    free = Plan.objects.create(slug="individual-free", name_en="Free", audience="individual", is_public=True, sort=0)
    pro = Plan.objects.create(slug="individual-pro", name_en="Pro", audience="individual", is_public=True, sort=1)
    for plan, t, m, a in ((free, 3, False, "weekly"), (pro, 40, True, "daily")):
        PlanFeature.objects.create(plan=plan, feature=tailor, value_json=t)
        PlanFeature.objects.create(plan=plan, feature=match, value_json=m)
        PlanFeature.objects.create(plan=plan, feature=alerts, value_json=a)
    user = User.objects.create_user(email="ent-user@example.test", password=None, role="jobseeker")
    return {"user": user, "free": free, "pro": pro}


def test_off_by_default_never_refuses_but_still_counts(world):
    u = world["user"]
    for _ in range(10):
        ent.consume(u, "cv_tailor")  # the free plan allows 3: nothing is refused while enforcement is off
    assert ent.used(u, "cv_tailor") == 10  # but the admin can see the usage
    assert ent.check(u, "match_explanation").value is False  # still computed


def test_free_plan_limit_is_enforced_and_counted(world):
    _enforce()
    u = world["user"]
    for _ in range(3):
        ent.consume(u, "cv_tailor")
    with pytest.raises(ent.EntitlementDenied) as e:
        ent.consume(u, "cv_tailor")
    assert e.value.status_code == 402
    body = e.value.errors_payload
    assert body["code"] == "upgrade_required" and body["reason"] == "limit_reached"
    assert body["limit"] == 3 and body["used"] == 3
    assert [o["plan"] for o in body["upgrade_options"]] == ["individual-pro"]
    assert ent.used(u, "cv_tailor") == 3  # the refused call did not count


def test_bool_and_enum(world):
    _enforce()
    u = world["user"]
    with pytest.raises(ent.EntitlementDenied) as e:
        ent.check(u, "match_explanation")
    assert e.value.errors_payload["reason"] == "not_included"
    assert ent.resolve(u, "job_alerts").value == "weekly"


def test_subscription_beats_free_and_expired_does_not_count(world):
    _enforce()
    u = world["user"]
    Subscription.objects.create(subject_type="user", subject_id=str(u.pk), plan=world["pro"], status="active",
                                current_period_end=timezone.now() + timedelta(days=5))
    assert ent.resolve(u, "cv_tailor").value == 40
    Subscription.objects.update(current_period_end=timezone.now() - timedelta(days=1))
    assert ent.resolve(u, "cv_tailor").value == 3


def test_addon_and_extra_limit_grant_add_up(world):
    u = world["user"]
    AddonPurchase.objects.create(subject_type="user", subject_id=str(u.pk), grants_json={"cv_tailor": 10})
    Grant.objects.create(target_type="user", target_id=str(u.pk), kind="extra_limit",
                         feature=Feature.objects.get(key="cv_tailor"), payload_json={"amount": 7}, reason="x")
    assert ent.resolve(u, "cv_tailor").value == 3 + 10 + 7


def test_expired_and_revoked_grants_do_not_apply(world):
    u = world["user"]
    f = Feature.objects.get(key="cv_tailor")
    Grant.objects.create(target_type="user", target_id=str(u.pk), kind="extra_limit", feature=f,
                         payload_json={"amount": 5}, reason="x", expires_at=timezone.now() - timedelta(hours=1))
    Grant.objects.create(target_type="user", target_id=str(u.pk), kind="extra_limit", feature=f,
                         payload_json={"amount": 5}, reason="x", revoked_at=timezone.now())
    assert ent.resolve(u, "cv_tailor").value == 3


def test_segment_and_all_grants(world):
    u = world["user"]
    f = Feature.objects.get(key="match_explanation")
    Grant.objects.create(target_type="segment", target_id="plan:individual-free", kind="feature_override",
                         feature=f, payload_json={"value": True}, reason="promo")
    assert ent.resolve(u, "match_explanation").value is True
    other = User.objects.create_user(email="ent-other@example.test", password=None, role="jobseeker")
    Subscription.objects.create(subject_type="user", subject_id=str(other.pk), plan=world["pro"], status="active")
    Grant.objects.all().delete()
    Grant.objects.create(target_type="all", kind="extra_limit", feature=Feature.objects.get(key="cv_tailor"),
                         payload_json={"amount": 1}, reason="all")
    assert ent.resolve(u, "cv_tailor").value == 4 and ent.resolve(other, "cv_tailor").value == 41


def test_plan_grant_when_no_subscription(world):
    u = world["user"]
    Grant.objects.create(target_type="user", target_id=str(u.pk), kind="plan", plan=world["pro"], reason="gift")
    assert ent.resolve(u, "cv_tailor").value == 40


def test_unlimited_and_unknown_feature(world):
    _enforce()
    u = world["user"]
    PlanFeature.objects.filter(plan=world["free"], feature__key="cv_tailor").update(value_json=-1)
    for _ in range(5):
        ent.consume(u, "cv_tailor")
    assert ent.check(u, "not_in_catalogue").value is True


def test_kill_switch_and_user_override_give_403(world):
    _enforce()
    u = world["user"]
    flag, _ = FeatureFlag.objects.update_or_create(key="cv_tailor", defaults={"label": "CV tailor", "is_enabled": True})
    flag, _ = FeatureFlag.objects.update_or_create(key="cv_tailor", defaults={"label": "CV tailor", "is_enabled": True})  # core 0019 seeds it
    FeatureOverride.objects.create(flag=flag, scope_type="user", scope_id=str(u.pk), enabled=False, reason="abuse")
    cache.clear()
    with pytest.raises(ent.EntitlementDenied) as e:
        ent.check(u, "cv_tailor")
    assert e.value.status_code == 403 and e.value.errors_payload["code"] == "feature_disabled"


def test_legacy_plan_is_mapped_when_not_linked(world):
    _enforce()
    Feature.objects.create(key="job_posts_active", type="limit", label_en="Posts")
    legacy = SubscriptionPlan.objects.create(name="LegacyStarter", job_posting_limit=2)
    u = world["user"]
    UserSubscription.objects.create(user=u, plan=legacy, status="active")
    assert ent.resolve(u, "job_posts_active").value == 2
    ent.check(u, "job_posts_active", current=1)
    with pytest.raises(ent.EntitlementDenied):
        ent.check(u, "job_posts_active", current=2)


def test_weights_are_admin_editable(world):
    assert ent.ai_credit_cost("cv_tailor", default=5) == 5
    from apps.payments.models import PricingSetting
    PricingSetting.objects.create(key="ai_credit_weights", value_json={"cv_tailor": 9})
    assert ent.ai_credit_cost("cv_tailor", default=5) == 9


@pytest.mark.django_db(transaction=True)
def test_concurrent_consumers_cannot_pass_the_limit(world):
    """Two threads race for the last unit. Needs a real database lock, so it runs only where one exists."""
    from django.db import connection
    if connection.vendor == "sqlite":
        pytest.skip("sqlite has no row locks; the lock is exercised on PostgreSQL")
    import threading
    _enforce()
    u = world["user"]
    for _ in range(2):
        ent.consume(u, "cv_tailor")
    results = []

    def go():
        try:
            ent.consume(u, "cv_tailor")
            results.append("ok")
        except ent.EntitlementDenied:
            results.append("denied")
        finally:
            connection.close()

    threads = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == ["denied", "ok"]
    assert UsageCounter.objects.get().used == 3


class _Tailor(APIView):
    permission_classes = [ent.RequiresFeature("cv_tailor", cost=1)]

    def post(self, request):
        return Response({"ok": True})


def test_permission_class_returns_structured_402(world, monkeypatch):
    from django.urls import path
    from rest_framework.test import APIRequestFactory, force_authenticate

    _enforce()
    u = world["user"]
    view = _Tailor.as_view()
    f = APIRequestFactory()
    for _ in range(3):
        req = f.post("/x/")
        force_authenticate(req, u)
        assert view(req).status_code == 200
    req = f.post("/x/")
    force_authenticate(req, u)
    resp = view(req)
    assert resp.status_code == 402
    resp.render()
    import json
    data = json.loads(resp.content)
    assert data["success"] is False
    assert data["errors"]["code"] == "upgrade_required"
    assert data["errors"]["feature"] == "cv_tailor"
    assert data["errors"]["upgrade_options"][0]["plan"] == "individual-pro"


def test_my_entitlements_endpoint(world):
    c = APIClient()
    c.force_authenticate(world["user"])
    r = c.get("/api/v1/payments/entitlements/me/")
    assert r.status_code == 200
    snap = r.json()["data"]["subjects"][0]
    assert snap["plan"] == "individual-free"
    assert {"cv_tailor", "match_explanation", "job_alerts"} <= {x["key"] for x in snap["features"]}
    assert APIClient().get("/api/v1/payments/entitlements/me/").status_code in (401, 403)

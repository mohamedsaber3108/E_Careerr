"""Spec 07 task 7: no-card trials with automatic downgrade, student verification, referral rewards."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag
from apps.payments import entitlements as ent
from apps.payments import promotions, services
from apps.payments.models import (Feature, Grant, Order, Package, Payment, Plan, PlanFeature, PricingSetting,
                                  Promotion, PromotionRedemption, Referral, StudentVerification, Subscription)

User = get_user_model()
pytestmark = pytest.mark.django_db


def _flag(on=True):
    FeatureFlag.objects.update_or_create(key=promotions.FLAG, defaults={"label": "Promotions", "is_enabled": on})
    cache.clear()


def _user(name):
    return User.objects.create_user(email=f"{name}@example.test", password=None, role="jobseeker")


@pytest.fixture
def world():
    feat = Feature.objects.create(key="cv_tailor", type="limit", period="month", label_en="CV tailor")
    free = Plan.objects.create(slug="individual-free", name_en="Free", audience="individual")
    pro = Plan.objects.create(slug="individual-pro", name_en="Pro", audience="individual")
    PlanFeature.objects.create(plan=free, feature=feat, value_json=3)
    PlanFeature.objects.create(plan=pro, feature=feat, value_json=40)
    pkg = Package.objects.create(name="Pro", slug="pro-m", audience="individual", price_amount=10000)
    trial = Promotion.objects.create(code="PRO7", kind="trial", value=7, plan=pro, is_active=True, per_user_limit=1)
    return {"pro": pro, "free": free, "pkg": pkg, "trial": trial}


# ── trials ──────────────────────────────────────────────────────────────────

def test_trial_gives_the_plan_with_no_card_then_reverts_by_itself(world):
    u = _user("t1")
    assert ent.resolve(u, "cv_tailor").value == 3
    sub = promotions.start_trial(u, "pro7")
    assert sub.status == "trial" and ent.resolve(u, "cv_tailor").value == 40
    assert (sub.current_period_end - sub.current_period_start).days == 7
    Subscription.objects.update(current_period_end=timezone.now() - timedelta(minutes=1))
    assert ent.resolve(u, "cv_tailor").value == 3  # downgrade needs no job
    assert promotions.expire_trials() == 1
    assert Subscription.objects.get().status == "expired"
    assert promotions.expire_trials() == 0


def test_trial_rules(world):
    u = _user("t2")
    promotions.start_trial(u, "PRO7")
    with pytest.raises(promotions.PromotionError) as e:
        promotions.start_trial(u, "PRO7")
    assert e.value.reason in ("per_user_limit", "already_subscribed")
    for field, value, reason in (("is_active", False, "inactive"), ("end_at", timezone.now() - timedelta(days=1), "expired")):
        Promotion.objects.filter(pk=world["trial"].pk).update(**{field: value})
        with pytest.raises(promotions.PromotionError) as e:
            promotions.start_trial(_user(f"x{field}"), "PRO7")
        assert e.value.reason == reason
        Promotion.objects.filter(pk=world["trial"].pk).update(is_active=True, end_at=None)


def test_trial_refused_when_it_would_ask_for_a_payment_method_or_has_no_days(world):
    Promotion.objects.filter(pk=world["trial"].pk).update(needs_payment_method=True)
    with pytest.raises(promotions.PromotionError) as e:
        promotions.start_trial(_user("t3"), "PRO7")
    assert e.value.reason == "needs_payment_method"
    Promotion.objects.filter(pk=world["trial"].pk).update(needs_payment_method=False, value=0)
    with pytest.raises(promotions.PromotionError) as e:
        promotions.start_trial(_user("t4"), "PRO7")
    assert e.value.reason == "misconfigured"


def test_trial_total_cap_and_paying_subscribers_are_refused(world):
    Promotion.objects.filter(pk=world["trial"].pk).update(max_redemptions=1)
    promotions.start_trial(_user("a"), "PRO7")
    with pytest.raises(promotions.PromotionError) as e:
        promotions.start_trial(_user("b"), "PRO7")
    assert e.value.reason == "exhausted"
    Promotion.objects.filter(pk=world["trial"].pk).update(max_redemptions=0)
    paying = _user("c")
    Subscription.objects.create(subject_type="user", subject_id=str(paying.pk), plan=world["pro"], status="active")
    with pytest.raises(promotions.PromotionError) as e:
        promotions.start_trial(paying, "PRO7")
    assert e.value.reason == "already_subscribed"


def test_trial_route_is_closed_until_the_switch_is_on(world):
    client = APIClient()
    client.force_authenticate(_user("route"))
    assert client.post("/api/v1/payments/trials/start/", {"code": "PRO7"}, format="json").status_code == 403
    _flag(True)
    r = client.post("/api/v1/payments/trials/start/", {"code": "PRO7"}, format="json")
    assert r.status_code == 201 and r.json()["data"]["plan"] == "individual-pro"
    assert client.post("/api/v1/payments/trials/start/", {"code": "PRO7"}, format="json").status_code == 400


# ── student verification ────────────────────────────────────────────────────

def test_student_flow_submit_decide_expire(world):
    u, staff = _user("s1"), _user("staff")
    v = promotions.submit_student_verification(u, "Cairo University", "upload:abc123")
    with pytest.raises(promotions.PromotionError) as e:
        promotions.submit_student_verification(u, "Cairo University")
    assert e.value.reason == "already_pending"
    assert not promotions.student_ok(u)
    promotions.decide_student_verification(v, True, staff, "ID checked")
    v.refresh_from_db()
    assert v.status == "approved" and v.decided_by == staff and promotions.student_ok(u)
    assert (v.expires_at - timezone.now()).days >= promotions.STUDENT_VALID_DAYS - 1
    with pytest.raises(promotions.PromotionError) as e:
        promotions.decide_student_verification(v, False, staff)
    assert e.value.reason == "already_decided"
    StudentVerification.objects.update(expires_at=timezone.now() - timedelta(days=1))
    assert not promotions.student_ok(u)


def test_student_rejection_and_blank_institution(world):
    u = _user("s2")
    with pytest.raises(promotions.PromotionError):
        promotions.submit_student_verification(u, "  ")
    v = promotions.submit_student_verification(u, "AUC")
    promotions.decide_student_verification(v, False, _user("s2staff"), "unreadable")
    v.refresh_from_db()
    assert v.status == "rejected" and v.expires_at is None and not promotions.student_ok(u)
    promotions.submit_student_verification(u, "AUC")  # may try again


def test_student_route(world):
    _flag(True)
    client = APIClient()
    client.force_authenticate(_user("s3"))
    r = client.post("/api/v1/payments/student-verification/", {"institution": "Ain Shams"}, format="json")
    assert r.status_code == 201 and r.json()["data"]["status"] == "pending"
    got = client.get("/api/v1/payments/student-verification/").json()["data"]
    assert got["verified"] is False and got["verification"]["institution"] == "Ain Shams"


# ── referrals ───────────────────────────────────────────────────────────────

def _program(**kw):
    value = {"enabled": True, "reward_plan": "individual-pro", "reward_months": 1, "both_sides": True,
             "yearly_cap_months": 12, **kw}
    PricingSetting.objects.update_or_create(key="referral_program", defaults={"value_json": value})


def _pay(user, world):
    order = Order.objects.create(user=user, package=world["pkg"], subtotal=10000, total=10000, status="pending")
    pay = Payment.objects.create(order=order, amount=10000, currency="EGP", provider="stripe",
                                 status=Payment.Status.PROCESSING, platform_code=order.platform_code)
    services.mark_order_paid(order=order, payment=pay)
    return order


def test_program_is_off_by_default(world):
    referrer = _user("r0")
    with pytest.raises(promotions.PromotionError) as e:
        promotions.claim_referral(_user("n0"), promotions.code_for(referrer).code)
    assert e.value.reason == "program_off"


def test_claim_rules(world):
    _program()
    referrer, new = _user("r1"), _user("n1")
    code = promotions.code_for(referrer).code
    assert promotions.code_for(referrer).code == code  # stable
    for who, c, reason in ((referrer, code, "self_referral"), (new, "NOPE", "unknown")):
        with pytest.raises(promotions.PromotionError) as e:
            promotions.claim_referral(who, c)
        assert e.value.reason == reason
    promotions.claim_referral(new, code.lower())
    with pytest.raises(promotions.PromotionError) as e:
        promotions.claim_referral(new, code)
    assert e.value.reason == "already_referred"
    old = _user("old")
    User.objects.filter(pk=old.pk).update(date_joined=timezone.now() - timedelta(days=60))
    with pytest.raises(promotions.PromotionError) as e:
        promotions.claim_referral(User.objects.get(pk=old.pk), code)
    assert e.value.reason == "not_a_new_account"


def test_first_paid_order_rewards_both_once(world):
    _program(reward_months=2)
    referrer, referee = _user("r2"), _user("n2")
    promotions.claim_referral(referee, promotions.code_for(referrer).code)
    assert ent.resolve(referee, "cv_tailor").value == 3
    _pay(referee, world)
    ref = Referral.objects.get()
    assert ref.status == "rewarded" and ref.qualifying_order_id
    assert ent.resolve(referrer, "cv_tailor").value == 40 and ent.resolve(referee, "cv_tailor").value == 40
    g = Grant.objects.filter(kind="plan").first()
    assert 55 <= (g.expires_at - timezone.now()).days <= 60
    _pay(referee, world)
    assert Grant.objects.filter(kind="plan").count() == 2  # not rewarded twice


def test_one_sided_reward_and_free_orders_do_not_qualify(world):
    _program(both_sides=False)
    referrer, referee = _user("r3"), _user("n3")
    promotions.claim_referral(referee, promotions.code_for(referrer).code)
    free = Order.objects.create(user=referee, package=world["pkg"], subtotal=0, total=0, status="paid")
    assert promotions.qualify_referral(free) is None
    _pay(referee, world)
    assert Grant.objects.filter(kind="plan").count() == 1
    assert ent.resolve(referee, "cv_tailor").value == 3


def test_yearly_cap_stops_a_referrer_farming_rewards(world):
    _program(yearly_cap_months=1)
    referrer = _user("r4")
    code = promotions.code_for(referrer).code
    a, b = _user("n4a"), _user("n4b")
    promotions.claim_referral(a, code)
    promotions.claim_referral(b, code)  # still under the cap when claimed
    _pay(a, world)
    with pytest.raises(promotions.PromotionError) as e:
        promotions.claim_referral(_user("n4c"), code)
    assert e.value.reason == "referrer_cap_reached"
    _pay(b, world)
    assert Referral.objects.get(referee=b).status == "rejected"
    assert Grant.objects.filter(target_id=str(referrer.pk), kind="plan").count() == 1


def test_referral_routes(world):
    _program()
    _flag(True)
    referrer, new = _user("r5"), _user("n5")
    c1, c2 = APIClient(), APIClient()
    c1.force_authenticate(referrer)
    c2.force_authenticate(new)
    mine = c1.get("/api/v1/payments/referrals/me/").json()["data"]
    assert mine["enabled"] and mine["code"] and mine["invited"] == 0
    assert c2.post("/api/v1/payments/referrals/claim/", {"code": mine["code"]}, format="json").status_code == 201
    assert c1.get("/api/v1/payments/referrals/me/").json()["data"]["invited"] == 1


def test_expire_trials_task(world):
    from apps.payments.tasks import expire_trials

    promotions.start_trial(_user("task"), "PRO7")
    Subscription.objects.update(current_period_end=timezone.now() - timedelta(hours=1))
    assert expire_trials() == 1
    assert Subscription.objects.get().status == "expired"

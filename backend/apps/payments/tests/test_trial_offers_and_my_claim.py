"""Customer pages: which trials a user can start now, and the referral claim state."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag
from apps.payments import promotions
from apps.payments.models import Plan, PricingSetting, Promotion, Referral, Subscription

User = get_user_model()
pytestmark = pytest.mark.django_db
OFFERS = "/api/v1/payments/trials/available/"


@pytest.fixture(autouse=True)
def _on():
    FeatureFlag.objects.update_or_create(key=promotions.FLAG, defaults={"label": "Promotions", "is_enabled": True})
    cache.clear()


def _client(email):
    u = User.objects.create_user(email=email, password=None, role="jobseeker")
    c = APIClient()
    c.force_authenticate(u)
    return c, u


@pytest.fixture
def pro():
    return Plan.objects.create(slug="individual-pro", name_en="Pro", name_ar="برو", audience="individual")


def test_offer_lists_an_eligible_trial_and_hides_it_once_used_or_subscribed(pro):
    Promotion.objects.create(code="PRO7", kind="trial", value=7, plan=pro, is_active=True, per_user_limit=1)
    c, u = _client("to1@example.test")
    assert c.get(OFFERS).json()["data"]["offers"] == [
        {"code": "PRO7", "plan": "individual-pro", "plan_name_en": "Pro", "plan_name_ar": "برو", "days": 7}]
    assert c.post("/api/v1/payments/trials/start/", {"code": "PRO7"}, format="json").status_code == 201
    assert c.get(OFFERS).json()["data"]["offers"] == []
    assert Subscription.objects.filter(subject_id=str(u.pk)).count() == 1


@pytest.mark.parametrize("fields", [
    {"is_active": False}, {"needs_payment_method": True}, {"requires": "student_verification"},
    {"max_redemptions": 1}, {"value": 0},
])
def test_offer_hides_trials_that_would_be_refused(pro, fields):
    base = {"code": "PRO7", "kind": "trial", "value": 7, "plan": pro, "is_active": True, "per_user_limit": 1}
    p = Promotion.objects.create(**{**base, **fields})
    if fields.get("max_redemptions"):
        other, ou = _client("to-other@example.test")
        promotions.start_trial(ou, "PRO7")
    c, _ = _client("to2@example.test")
    assert c.get(OFFERS).json()["data"]["offers"] == [], p.code


def test_offer_endpoint_is_off_with_the_promotions_switch():
    FeatureFlag.objects.filter(key=promotions.FLAG).update(is_enabled=False)
    cache.clear()
    c, _ = _client("to3@example.test")
    assert c.get(OFFERS).status_code in (403, 404)
    assert APIClient().get(OFFERS).status_code in (401, 403)


def test_referral_me_shows_my_claim_state(pro):
    PricingSetting.objects.update_or_create(key="referral_program", defaults={"value_json": {
        **promotions.REFERRAL_DEFAULTS, "enabled": True}})
    inviter, iu = _client("ref-a@example.test")
    guest, gu = _client("ref-b@example.test")
    code = inviter.get("/api/v1/payments/referrals/me/").json()["data"]
    assert code["my_claim"] is None and code["invited"] == 0
    assert guest.post("/api/v1/payments/referrals/claim/", {"code": code["code"]}, format="json").status_code == 201
    assert guest.get("/api/v1/payments/referrals/me/").json()["data"]["my_claim"] == {"status": "pending"}
    assert inviter.get("/api/v1/payments/referrals/me/").json()["data"]["invited"] == 1
    assert Referral.objects.get().referrer_id == iu.pk

"""Spec 14 E11: Rashid explains a plan limit and the plan that removes it. Read only; never touches account or safety."""
import datetime
import re
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag
from apps.payments import entitlements as ent
from apps.payments.models import Feature, Plan, PlanFeature, PlanPrice, Subscription, UsageCounter
from apps.rashid import upgrade_moment

User = get_user_model()
pytestmark = pytest.mark.django_db
URL = "/api/v1/rashid/upgrade-moment/"
APPS = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _flag(key=upgrade_moment.FLAG, on=True):
    FeatureFlag.objects.update_or_create(key=key, defaults={"label": key, "is_enabled": on})
    cache.clear()


@pytest.fixture
def user():
    return User.objects.create_user(email="um@example.test", password="pw-12345-Ok")


def _client(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


@pytest.fixture
def plans():
    limit, _ = Feature.objects.get_or_create(key="cv_tailor", defaults={
        "type": "limit", "period": "month", "label_en": "CV tailoring", "label_ar": "تخصيص السيرة", "audience": "individual"})
    boolean, _ = Feature.objects.get_or_create(key="match_explanation", defaults={
        "type": "bool", "period": "none", "label_en": "Match explanation", "label_ar": "شرح التوافق", "audience": "individual"})
    free = Plan.objects.create(slug="individual-free", name_en="Free", name_ar="مجاني", audience="individual", is_public=True, sort=0)
    pro = Plan.objects.create(slug="individual-pro", name_en="Pro", name_ar="برو", audience="individual", is_public=True, sort=1)
    PlanFeature.objects.create(plan=free, feature=limit, value_json=2)
    PlanFeature.objects.create(plan=pro, feature=limit, value_json=20)
    PlanFeature.objects.create(plan=free, feature=boolean, value_json=False)
    PlanFeature.objects.create(plan=pro, feature=boolean, value_json=True)
    PlanPrice.objects.create(plan=pro, interval="month", amount=9900, currency="EGP", is_active=True,
                             valid_from=timezone.now() - datetime.timedelta(days=1))
    return free, pro


def _use(user, key, n):
    feature = Feature.objects.get(key=key)
    UsageCounter.objects.create(subject_type="user", subject_id=str(user.pk), feature=feature,
                                period_start=ent.period_start(feature.period), used=n)


def _ask(user, feature, lang="en"):
    return _client(user).post(URL, {"feature": feature, "lang": lang}, format="json")


# ---- the switch and who may call -----------------------------------------------------------------------------

def test_the_route_is_closed_while_the_switch_is_off(user, plans):
    row = FeatureFlag.objects.get(key=upgrade_moment.FLAG)
    assert row.is_enabled is False and row.category == "catalogue"
    r = _ask(user, "cv_tailor")
    assert r.status_code == 403 and r.json()["errors"]["code"] == "feature_disabled"
    FeatureFlag.objects.filter(key=upgrade_moment.FLAG).delete()  # no row behaves the same
    cache.clear()
    assert _ask(user, "cv_tailor").status_code == 403


def test_signed_out_is_401_and_a_bad_body_is_400(user, plans):
    _flag()
    assert APIClient().post(URL, {"feature": "cv_tailor"}, format="json").status_code == 401
    for body in ({}, {"feature": ""}, {"feature": 5}, {"feature": "x" * 80}):
        assert _client(user).post(URL, body, format="json").status_code == 400


# ---- the explanation ------------------------------------------------------------------------------------------

def test_a_limit_that_was_reached_is_explained_with_the_plan_that_removes_it(user, plans):
    _flag()
    _use(user, "cv_tailor", 2)
    d = _ask(user, "cv_tailor").json()["data"]
    assert d["needed"] is True and d["reason"] == "limit_reached" and (d["used"], d["limit"]) == (2, 2)
    assert "you have used 2 of 2 CV tailoring this month" in d["text"]
    assert "The Pro (99 EGP) plan gives you 20." in d["text"]
    assert "never limited" in d["text"]
    assert [o["plan"] for o in d["upgrade_options"]] == ["individual-pro"]


def test_a_price_that_is_not_live_is_never_quoted(user, plans):
    _flag()
    PlanPrice.objects.update(is_active=False)
    _use(user, "cv_tailor", 2)
    text = _ask(user, "cv_tailor").json()["data"]["text"]
    assert "The Pro plan gives you 20." in text and "EGP" not in text


def test_the_same_in_arabic(user, plans):
    _flag()
    _use(user, "cv_tailor", 2)
    d = _ask(user, "cv_tailor", "ar").json()["data"]
    assert "استخدمتَ 2 من 2 من «تخصيص السيرة» هذا الشهر" in d["text"]
    assert "باقة برو (99 EGP) تمنحك 20." in d["text"]
    assert "لا تتقيّد أبدًا" in d["text"]


def test_a_feature_the_plan_does_not_include_is_explained(user, plans):
    _flag()
    d = _ask(user, "match_explanation").json()["data"]
    assert d["needed"] is True and d["reason"] == "not_included"
    assert d["text"].startswith("Match explanation is not part of your current plan.")
    assert "The Pro" in d["text"] and "included" in d["text"]


def test_no_moment_while_the_plan_still_allows_it(user, plans):
    _flag()
    _use(user, "cv_tailor", 1)
    assert _ask(user, "cv_tailor").json()["data"] == {"needed": False}


def test_a_paid_plan_user_below_the_limit_gets_no_moment(user, plans):
    _flag()
    Subscription.objects.create(subject_type="user", subject_id=str(user.pk), plan=plans[1], status="active",
                                current_period_end=timezone.now() + datetime.timedelta(days=5))
    cache.clear()
    assert _ask(user, "match_explanation").json()["data"] == {"needed": False}


def test_with_no_better_plan_it_says_nothing_is_lost(user, plans):
    _flag()
    Plan.objects.filter(slug="individual-pro").update(is_public=False)
    _use(user, "cv_tailor", 2)
    d = _ask(user, "cv_tailor").json()["data"]
    assert d["upgrade_options"] == [] and "Nothing is lost" in d["text"]


def test_the_numbers_come_from_the_server_never_the_client(user, plans):
    _flag()
    _use(user, "cv_tailor", 2)
    r = _client(user).post(URL, {"feature": "cv_tailor", "used": 0, "limit": 999, "plan": "individual-pro"}, format="json")
    d = r.json()["data"]
    assert (d["used"], d["limit"]) == (2, 2)


def test_another_persons_usage_is_never_read(user, plans):
    _flag()
    other = User.objects.create_user(email="um-other@example.test", password="pw-12345-Ok")
    _use(other, "cv_tailor", 2)
    assert _ask(user, "cv_tailor").json()["data"] == {"needed": False}


def test_a_switched_off_feature_is_not_a_plan_problem(user, plans):
    _flag()
    FeatureFlag.objects.update_or_create(key="cv_tailor", defaults={"label": "x", "is_enabled": False})
    cache.clear()
    assert _ask(user, "cv_tailor").json()["data"] == {"needed": False, "switched_off": True}


def test_an_unknown_key_is_not_explained(user, plans):
    _flag()
    assert _ask(user, "no_such_feature").json()["data"] == {"unknown": True, "needed": False}


# ---- never account or safety ---------------------------------------------------------------------------------

@pytest.mark.parametrize("key", sorted(upgrade_moment.EXEMPT_FEATURES))
def test_account_and_safety_features_never_get_an_upgrade_moment(user, plans, key):
    _flag()
    Feature.objects.get_or_create(key=key, defaults={"type": "bool", "label_en": key, "audience": "individual"})
    assert _ask(user, key).json()["data"] == {"exempt": True, "needed": False}


def test_asking_changes_nothing(user, plans):
    _flag()
    _use(user, "cv_tailor", 2)
    before = (UsageCounter.objects.count(), PlanFeature.objects.count(), Subscription.objects.count())
    _ask(user, "cv_tailor")
    _ask(user, "match_explanation")
    assert (UsageCounter.objects.count(), PlanFeature.objects.count(), Subscription.objects.count()) == before
    assert UsageCounter.objects.get().used == 2


def test_no_model_is_called():
    source = (APPS / "rashid" / "upgrade_moment.py").read_text(encoding="utf-8")
    assert not re.search(r"bedrock|invoke_model|gateway|openai|anthropic", source, re.I)


def test_no_account_sign_in_or_privacy_route_is_gated_by_a_plan():
    """The apps that hold sign-in, account, consent and data-rights code never use an entitlement check."""
    pattern = re.compile(r"RequiresFeature|RequiresLevel|RequiresMinLevel|entitlements\.(check|consume)|consume_user|check_user")
    offenders = []
    for app in ("accounts", "legal"):
        for path in (APPS / app).rglob("*.py"):
            name = str(path)
            if "/tests" in name or path.name.startswith(("tests_", "test_")) or "/migrations/" in name:
                continue
            if pattern.search(path.read_text(encoding="utf-8")):
                offenders.append(name)
    assert offenders == []

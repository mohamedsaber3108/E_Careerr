"""Spec 14 T2: entitlements shadow mode counts would-be refusals and refuses nobody."""
import pytest
from django.contrib.auth import get_user_model

from apps.core.models import FeatureFlag
from apps.payments import entitlements as ent
from apps.payments.models import EntitlementShadowCount, Feature, Plan, PlanFeature

pytestmark = pytest.mark.django_db


def _switch(key, on):
    FeatureFlag.objects.update_or_create(key=key, defaults={"label": key, "is_enabled": on})


@pytest.fixture
def setup():
    user = get_user_model().objects.create_user(email="shadow@example.com", password="x-123456789")
    plan = Plan.objects.create(slug="individual-free", name_en="Free", name_ar="مجاني", audience="individual",
                               is_active=True, is_public=True)
    bool_f = Feature.objects.create(key="cv_tailor_x", type="bool", period="none", audience="individual",
                                    label_en="Tailor", label_ar="تخصيص", is_active=True)
    lim_f = Feature.objects.create(key="cover_letters_x", type="limit", period="month", audience="individual",
                                   label_en="Letters", label_ar="خطابات", is_active=True)
    PlanFeature.objects.create(plan=plan, feature=bool_f, value_json=False)
    PlanFeature.objects.create(plan=plan, feature=lim_f, value_json=1)
    return user


def _total(**kw):
    return sum(EntitlementShadowCount.objects.filter(**kw).values_list("count", flat=True))


def test_mode_order_off_shadow_enforce():
    _switch("entitlements_shadow", False)
    _switch("entitlements_enforced", False)
    assert ent.mode() == "off"
    _switch("entitlements_shadow", True)
    assert ent.mode() == "shadow"
    _switch("entitlements_enforced", True)
    assert ent.mode() == "enforce"  # enforcement always wins, shadow can never weaken it


def test_shadow_counts_but_never_refuses(setup):
    _switch("entitlements_shadow", True)
    _switch("entitlements_enforced", False)
    ent.check_user(setup, "cv_tailor_x")  # not included in the plan: would refuse
    ent.consume_user(setup, "cover_letters_x")  # first letter fits the limit of 1
    ent.consume_user(setup, "cover_letters_x")  # second would refuse
    assert _total(feature_key="cv_tailor_x", reason="not_included", plan_slug="individual-free") == 1
    assert _total(feature_key="cover_letters_x", reason="limit_reached") == 1
    assert not EntitlementShadowCount.objects.filter(feature_key="cover_letters_x", reason="not_included").exists()


def test_off_writes_nothing(setup):
    _switch("entitlements_shadow", False)
    _switch("entitlements_enforced", False)
    ent.check_user(setup, "cv_tailor_x")
    assert EntitlementShadowCount.objects.count() == 0


def test_enforce_still_refuses_and_writes_no_shadow_rows(setup):
    _switch("entitlements_shadow", True)
    _switch("entitlements_enforced", True)
    with pytest.raises(ent.EntitlementDenied):
        ent.check_user(setup, "cv_tailor_x")
    assert EntitlementShadowCount.objects.count() == 0


def test_switched_off_feature_is_refused_in_every_mode_and_not_counted(setup):
    _switch("entitlements_shadow", True)
    _switch("entitlements_enforced", False)
    _switch("cv_tailor_x", False)
    with pytest.raises(ent.EntitlementDenied):
        ent.check_user(setup, "cv_tailor_x")
    assert EntitlementShadowCount.objects.count() == 0


def test_one_request_through_requires_features_counts_once(setup, rf):
    _switch("entitlements_shadow", True)
    _switch("entitlements_enforced", False)
    perm = ent.RequiresFeatures(("cover_letters_x", 1))()
    request = rf.post("/x")
    request.user = setup
    for _ in range(3):
        assert perm.has_permission(request, None) is True
    # 3 requests against a limit of 1: the 2nd and 3rd would refuse, each counted once.
    assert _total(feature_key="cover_letters_x", reason="limit_reached") == 2


def test_snapshot_reports_mode(setup):
    _switch("entitlements_shadow", True)
    _switch("entitlements_enforced", False)
    assert ent.snapshot(setup)["mode"] == "shadow"

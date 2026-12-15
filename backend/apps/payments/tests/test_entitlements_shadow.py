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


def test_check_level_in_shadow_counts_and_does_not_refuse(setup):
    _switch("entitlements_shadow", True)
    _switch("entitlements_enforced", False)
    f = Feature.objects.create(key="insights_x", type="enum", period="none", audience="individual",
                               enum_values=["basic", "full"], label_en="Insights", label_ar="رؤى", is_active=True)
    PlanFeature.objects.create(plan=Plan.objects.get(slug="individual-free"), feature=f, value_json="basic")
    ent.check_level(ent.subject_of(setup), "insights_x", "full")  # no raise
    assert _total(feature_key="insights_x", reason="level_too_low") == 1


def test_a_failing_reason_never_breaks_a_request_in_shadow(setup, monkeypatch):
    """The would-be reason is computed inside the shadow guard: an error there is logged, the request goes on."""
    _switch("entitlements_shadow", True)
    _switch("entitlements_enforced", False)

    def boom(*a, **k):
        raise RuntimeError("counter read failed")

    monkeypatch.setattr(ent, "used", boom)
    monkeypatch.setattr(ent, "_allowed", boom)
    ent.check_user(setup, "cover_letters_x")  # no raise
    ent.check_user(setup, "cv_tailor_x")      # no raise
    assert EntitlementShadowCount.objects.count() == 0


def test_ai_credits_are_watched_in_shadow_counted_once_and_never_refused(setup):
    from apps.payments import ai_credits

    _switch("entitlements_shadow", True)
    _switch("entitlements_enforced", False)
    f = Feature.objects.create(key="ai_credits", type="limit", period="month", audience="individual",
                               label_en="AI credits", label_ar="رصيد الذكاء الاصطناعي", is_active=True)
    PlanFeature.objects.create(plan=Plan.objects.get(slug="individual-free"), feature=f, value_json=2)
    for _ in range(3):
        ai_credits.precheck(setup.pk, "rashid_message")  # never raises in shadow
        ai_credits.charge(setup.pk, "rashid_message")
    assert ent.used(ent.pick_subject(setup, "ai_credits"), "ai_credits") == 3
    # only the 3rd call was over the limit of 2, and the charge after it is muted: counted once
    assert _total(feature_key="ai_credits", reason="limit_reached") == 1


def test_ai_credits_precheck_never_raises_in_shadow_even_on_errors(setup, monkeypatch):
    from apps.payments import ai_credits

    _switch("entitlements_shadow", True)
    _switch("entitlements_enforced", False)
    Feature.objects.create(key="ai_credits", type="limit", period="month", audience="individual",
                           label_en="AI credits", label_ar="رصيد", is_active=True)

    def boom(*a, **k):
        raise RuntimeError("plan lookup failed")

    monkeypatch.setattr(ent, "check_user", boom)
    ai_credits.precheck(setup.pk, "rashid_message")  # no raise


def test_ai_credits_untouched_when_both_switches_are_off(setup):
    from apps.payments import ai_credits

    _switch("entitlements_shadow", False)
    _switch("entitlements_enforced", False)
    Feature.objects.create(key="ai_credits", type="limit", period="month", audience="individual",
                           label_en="AI credits", label_ar="رصيد", is_active=True)
    ai_credits.precheck(setup.pk, "rashid_message")
    ai_credits.charge(setup.pk, "rashid_message")
    assert ent.used(ent.pick_subject(setup, "ai_credits"), "ai_credits") == 0
    assert EntitlementShadowCount.objects.count() == 0


def test_admin_totals_line_is_bilingual_and_uses_feature_names(setup):
    from apps.payments.admin import shadow_totals_line

    _switch("entitlements_shadow", True)
    _switch("entitlements_enforced", False)
    ent.check_user(setup, "cv_tailor_x")
    ent.check_user(setup, "cv_tailor_x")
    line = shadow_totals_line(EntitlementShadowCount.objects.all())
    assert "would be refused in this view: 2" in line and "Tailor 2" in line
    assert "مراقبة فقط" in line and "تخصيص 2" in line
    assert "cv_tailor_x" not in line


def test_snapshot_reports_mode(setup):
    _switch("entitlements_shadow", True)
    _switch("entitlements_enforced", False)
    assert ent.snapshot(setup)["mode"] == "shadow"

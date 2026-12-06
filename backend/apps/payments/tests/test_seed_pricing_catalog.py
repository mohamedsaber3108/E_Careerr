"""Spec 07 task 2: the catalogue seed is idempotent, never deletes, never sells, never overwrites admin edits."""
import pytest
from django.core.management import call_command

from apps.core.models import FeatureFlag, SubscriptionPlan
from apps.payments.models import Feature, Package, Plan, PlanFeature, PlanPrice, PricingSetting

pytestmark = pytest.mark.django_db


def _seed(*args):
    call_command("seed_pricing_catalog", *args, verbosity=0)


def test_seed_loads_catalogue_matrix_and_inactive_prices():
    _seed()
    assert Feature.objects.filter(key__in=["cv_tailor", "job_posts_active", "api_access"]).count() == 3
    assert Feature.objects.get(key="job_alerts").enum_values == ["weekly", "daily", "instant"]
    assert Feature.objects.get(key="job_posts_active").legacy_field == "job_posting_limit"
    assert Plan.objects.filter(slug="individual-pro").exists()
    assert PlanFeature.objects.get(plan__slug="individual-pro", feature__key="cv_tailor").value_json == 40
    # nothing is public and no price can be sold until an admin approves it
    assert not Plan.objects.filter(is_public=True).exists()
    assert PlanPrice.objects.exists() and not PlanPrice.objects.filter(is_active=True).exists()
    assert PricingSetting.objects.get(key="ai_credit_weights").value_json["cv_tailor"] == 5
    flag = FeatureFlag.objects.get(key="entitlements_enforced")
    assert flag.is_enabled is False


def test_seed_is_idempotent_and_never_touches_packages():
    pkg = Package.objects.create(name="Pro", slug="individual-pro-monthly", audience="individual",
                                 price_amount=12345, interval="month")
    _seed()
    counts = (Feature.objects.count(), Plan.objects.count(), PlanFeature.objects.count(), PlanPrice.objects.count())
    _seed()
    assert counts == (Feature.objects.count(), Plan.objects.count(), PlanFeature.objects.count(),
                      PlanPrice.objects.count())
    pkg.refresh_from_db()
    assert pkg.price_amount == 12345  # the live SKU price is unchanged
    assert PlanPrice.objects.get(plan__slug="individual-pro", interval="month").package_id == pkg.pk


def test_admin_edits_survive_a_rerun_but_force_restores():
    _seed()
    plan = Plan.objects.get(slug="individual-pro")
    PlanFeature.objects.filter(plan=plan, feature__key="cv_tailor").update(value_json=999)
    Plan.objects.filter(pk=plan.pk).update(admin_edited=True, name_en="Pro+")
    _seed()
    assert PlanFeature.objects.get(plan=plan, feature__key="cv_tailor").value_json == 999
    assert Plan.objects.get(pk=plan.pk).name_en == "Pro+"
    _seed("--force")
    assert PlanFeature.objects.get(plan=plan, feature__key="cv_tailor").value_json == 40


def test_existing_legacy_plans_are_linked_not_duplicated():
    legacy = SubscriptionPlan.objects.create(name="Growth", job_posting_limit=25)
    _seed()
    assert Plan.objects.get(slug="employer-growth").legacy_plan_id == legacy.pk
    assert SubscriptionPlan.objects.count() == 1

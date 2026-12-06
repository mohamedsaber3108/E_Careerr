"""Spec 07 task 1: catalogue models keep their rules at the database level."""
import pytest
from django.db import IntegrityError, transaction

from apps.payments.models import Feature, Plan, PlanFeature, PlanPrice, PricingSetting

pytestmark = pytest.mark.django_db


def _plan(slug="individual-pro"):
    return Plan.objects.create(slug=slug, name_en="Pro", audience="individual")


def test_new_plan_is_private_and_unpriced():
    plan = _plan()
    assert plan.is_public is False
    assert plan.prices.count() == 0


def test_matrix_row_is_unique_per_plan_and_feature():
    plan, feat = _plan(), Feature.objects.create(key="cv_tailor", type="limit", period="month", label_en="CV tailor")
    PlanFeature.objects.create(plan=plan, feature=feat, value_json=40)
    with pytest.raises(IntegrityError), transaction.atomic():
        PlanFeature.objects.create(plan=plan, feature=feat, value_json=5)


def test_price_versions_are_unique_and_new_price_is_not_sellable_by_default():
    plan = _plan()
    first = PlanPrice.objects.create(plan=plan, interval="month", amount=9900, version=1)
    assert first.is_active is False
    PlanPrice.objects.create(plan=plan, interval="month", amount=12900, version=2)
    with pytest.raises(IntegrityError), transaction.atomic():
        PlanPrice.objects.create(plan=plan, interval="month", amount=1, version=2)


def test_negative_price_is_refused():
    with pytest.raises(IntegrityError), transaction.atomic():
        PlanPrice.objects.create(plan=_plan(), interval="year", amount=-1)


def test_pricing_setting_holds_editable_weights():
    PricingSetting.objects.create(key="ai_credit_weights", value_json={"rashid_message": 1})
    assert PricingSetting.objects.get(key="ai_credit_weights").value_json["rashid_message"] == 1

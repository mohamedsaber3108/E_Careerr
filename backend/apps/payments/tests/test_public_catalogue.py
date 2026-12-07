"""Spec 07 task 12: the public catalogue shows only public plans, approved prices and included features."""
import pytest
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.payments.models import Plan, PlanPrice

pytestmark = pytest.mark.django_db
URL = "/api/v1/payments/catalogue/"


def _get(query=""):
    r = APIClient().get(URL + query)  # no login
    assert r.status_code == 200
    return r.json()["data"]["plans"]


def test_a_freshly_seeded_catalogue_shows_nothing_so_no_visibility_changes():
    call_command("seed_pricing_catalog", verbosity=0)
    assert _get() == []  # every plan is seeded private; the owner decides what is public


def test_public_plan_lists_included_features_with_both_labels_and_only_approved_prices():
    call_command("seed_pricing_catalog", verbosity=0)
    Plan.objects.filter(slug__in=["individual-pro", "employer-growth"]).update(is_public=True)
    PlanPrice.objects.filter(plan__slug="individual-pro", interval="month").update(is_active=True)
    plans = _get()
    assert {p["slug"] for p in plans} == {"individual-pro", "employer-growth"}
    pro = next(p for p in plans if p["slug"] == "individual-pro")
    assert pro["prices"] == [{"interval": "month", "amount": 9900, "currency": "EGP"}]  # yearly is not approved
    by_key = {f["key"]: f for f in pro["features"]}
    assert by_key["cv_tailor"]["value"] == 40 and by_key["cv_tailor"]["period"] == "month"
    assert by_key["cv_tailor"]["label_ar"] and by_key["cv_tailor"]["label_en"] == "Cv tailor"
    assert "priority_support" not in by_key  # false cells are not listed
    growth = next(p for p in plans if p["slug"] == "employer-growth")
    assert growth["prices"] == []  # no approved price: the page asks for a quote
    assert "api_access" not in {f["key"] for f in growth["features"]}


def test_audience_filter_and_hidden_plans():
    call_command("seed_pricing_catalog", verbosity=0)
    Plan.objects.filter(slug__in=["individual-pro", "employer-growth", "employer-custom-template"]).update(is_public=True)
    assert [p["slug"] for p in _get("?audience=employer")] == ["employer-growth"]  # custom is never public
    assert [p["slug"] for p in _get("?audience=individual")] == ["individual-pro"]
    Plan.objects.filter(slug="individual-pro").update(is_active=False)
    from apps.payments import catalogue_cache
    catalogue_cache.invalidate()  # a queryset update sends no signal; admin edits use save() or invalidate themselves
    assert _get("?audience=individual") == []

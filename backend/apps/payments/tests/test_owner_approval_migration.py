"""Migration 0012: the owner's approval of 2026-12-07 marks seeded values and prices approved, and nothing an admin edited."""
import importlib
from pathlib import Path

import pytest
import yaml
from django.apps import apps as django_apps
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core.models import AuditEvent, FeatureFlag
from apps.payments import enforcement_guard
from apps.payments import entitlements as ent
from apps.payments.catalogue_suggested import ADMIN_SOURCE, SUGGESTED, SUGGESTED_SOURCE
from apps.payments.models import Plan, PlanFeature, PlanPrice, PricingSetting
from apps.payments.tests.gating_support import seed_catalogue

mig = importlib.import_module("apps.payments.migrations.0012_owner_approval_2026_12_07")
User = get_user_model()
pytestmark = pytest.mark.django_db
YAML = Path(__file__).resolve().parents[4] / "docs" / "kiro-plan" / "pricing" / "pricing_catalog.yaml"


def _run():
    mig.forward(django_apps, None)
    cache.clear()


def _seed():
    seed_catalogue(approve=False)
    Plan.objects.update(is_public=True)


def test_the_price_copy_in_the_migration_equals_the_yaml():
    plans = yaml.safe_load(YAML.read_text(encoding="utf-8"))["plans"]
    from_yaml = {slug: {p["interval"]: int(p["amount"]) for p in spec["prices"]}
                 for slug, spec in plans.items() if spec.get("prices") and not slug.endswith("custom-template")}
    assert from_yaml == mig.PRICES


def test_seeded_values_and_prices_become_approved_and_public():
    _seed()
    assert enforcement_guard.pending()  # nothing approved yet
    _run()
    assert enforcement_guard.pending() == {}
    assert not PlanFeature.objects.filter(source=SUGGESTED_SOURCE).exists()
    live = PlanPrice.objects.filter(is_active=True)
    assert live.count() == sum(len(v) for v in mig.PRICES.values())
    assert all(p.approved_at is not None and p.created_by_id is None for p in live)
    data = APIClient().get("/api/v1/payments/catalogue/?audience=individual").json()
    data = data.get("data", data)
    pro = next(p for p in data["plans"] if p["slug"] == "individual-pro")
    assert {(x["interval"], x["amount"]) for x in pro["prices"]} == {("month", 9900), ("year", 99000)}
    by_key = {f["key"]: f["value"] for f in pro["features"]}
    assert by_key["cover_letters"] == 40 and by_key["ats_score"] == 50
    vat = PricingSetting.objects.get(key="vat").value_json
    assert vat["rate_percent"] == 14 and vat["display_mode"] == "inclusive"
    row = AuditEvent.objects.get(action=mig.ACTION)
    assert row.actor_id is None and row.reason == "owner approval 2026-12-07" and row.after["approved_by"] is None
    assert len(row.after["cells"]) and len(row.after["prices"]) == live.count()


def test_a_value_an_admin_edited_is_untouched():
    _seed()
    edited = PlanFeature.objects.get(plan__slug="individual-pro", feature__key="cover_letters")
    edited.value_json, edited.source = 99, ADMIN_SOURCE
    edited.save()
    differs = PlanFeature.objects.get(plan__slug="individual-plus", feature__key="cover_letters")
    differs.value_json = 7  # still marked suggested, but no longer the catalogue value
    differs.save()
    price = PlanPrice.objects.get(plan__slug="individual-pro", interval="month")
    price.amount = 12300
    price.save()
    vat_row = PricingSetting.objects.get(key="vat")
    vat_row.value_json = {**vat_row.value_json, "rate_percent": 15}
    vat_row.updated_by = User.objects.create_user(email="vat-admin@example.test", password=None, role="admin")
    vat_row.save()
    _run()
    edited.refresh_from_db(), differs.refresh_from_db(), price.refresh_from_db()
    assert (edited.value_json, edited.source) == (99, ADMIN_SOURCE)
    assert (differs.value_json, differs.source) == (7, SUGGESTED_SOURCE)
    assert price.amount == 12300 and not price.is_active and price.approved_at is None
    assert PricingSetting.objects.get(key="vat").value_json["rate_percent"] == 15
    other = PlanFeature.objects.get(plan__slug="individual-pro", feature__key="ats_score")
    assert other.source == ADMIN_SOURCE and other.value_json == SUGGESTED["ats_score"]["individual-pro"]


def test_enforcement_stays_off_the_guard_allows_it_but_it_is_not_switched_on():
    _seed()
    _run()
    assert not ent.enforced()
    assert not FeatureFlag.objects.filter(key=ent.ENFORCE_FLAG, is_enabled=True).exists()
    flag, _ = FeatureFlag.objects.get_or_create(key=ent.ENFORCE_FLAG, defaults={"label": "Enforce", "is_enabled": False})
    admin = User.objects.create_user(email="guard-admin@example.test", password=None, role="admin")
    c = APIClient()
    c.force_authenticate(admin)
    # the guard no longer refuses; the check is made on the guard itself so the flag is not switched here
    request = type("R", (), {"data": {"is_enabled": True}, "user": admin})()
    assert enforcement_guard.check_request(request, flag) is None
    flag.refresh_from_db()
    assert flag.is_enabled is False


def test_planned_features_are_not_approved_or_switched_on():
    _seed()
    _run()
    from apps.payments.models import Feature
    for key in ("featured_jobs", "priority_support"):
        assert not PlanFeature.objects.filter(feature__key=key, source=ADMIN_SOURCE).exists()
        assert key not in SUGGESTED


def test_reverse_marks_only_this_step_unapproved_and_a_rerun_changes_nothing():
    _seed()
    _run()
    cell = PlanFeature.objects.get(plan__slug="individual-pro", feature__key="cover_letters")
    cell.value_json = 41  # admin edit after the approval: the reverse must not touch it
    cell.save()
    mig.reverse(django_apps, None)
    assert PlanFeature.objects.filter(source=SUGGESTED_SOURCE).exists()
    cell.refresh_from_db()
    assert cell.value_json == 41 and cell.source == ADMIN_SOURCE
    assert not PlanPrice.objects.filter(is_active=True).exists()
    assert PlanPrice.objects.filter(approved_at__isnull=False).count() == 0
    again = AuditEvent.objects.filter(action=mig.UNDO_ACTION).count()
    mig.reverse(django_apps, None)
    assert AuditEvent.objects.filter(action=mig.UNDO_ACTION).latest("id").after == {"cells": [], "prices": []}
    assert again == 1

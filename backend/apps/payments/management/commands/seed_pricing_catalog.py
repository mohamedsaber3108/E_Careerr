"""
Spec 07 task 2: load the feature catalogue and plan matrix from pricing_catalog.yaml.

Safe by design:
- Never deletes anything. Existing rows are left alone unless --force.
- A plan an admin edited (Plan.admin_edited) is skipped unless --force.
- Plans are created PRIVATE (is_public=False). Prices are created INACTIVE (is_active=False) as version 1,
  so nothing here changes what a customer pays. `payments.Package` rows (what checkout sells) are not
  touched, only linked by slug when they already exist. Final prices and VAT are the owner's decision;
  the admin pricing module is where they are approved and switched on.
- The `entitlements_enforced` switch is created OFF.
"""
from __future__ import annotations

from pathlib import Path

import yaml
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.core.models import FeatureFlag, SubscriptionPlan
from apps.payments.catalogue_labels import LABELS_AR
from apps.payments.models import Feature, Package, Plan, PlanFeature, PlanPrice, PricingSetting

DEFAULT_FILE = Path(__file__).resolve().parents[5] / "docs" / "kiro-plan" / "pricing" / "pricing_catalog.yaml"

# Catalogue plan slug -> legacy core.SubscriptionPlan name (linked only when that plan exists).
LEGACY_NAMES = {"employer-starter": "Starter", "employer-growth": "Growth", "employer-scale": "Scale"}



def _label(key: str) -> str:
    return key.replace("_", " ").capitalize()


class Command(BaseCommand):
    help = "Upsert the feature catalogue and plan matrix from pricing_catalog.yaml (idempotent, never deletes)."

    def add_arguments(self, parser):
        parser.add_argument("--file", default=str(DEFAULT_FILE))
        parser.add_argument("--force", action="store_true", help="Overwrite rows an admin may have edited")

    def handle(self, *args, **opts):
        path = Path(opts["file"])
        if not path.is_file():
            raise CommandError(f"Catalogue file not found: {path}")
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        force = opts["force"]
        stats = {"features": 0, "plans": 0, "cells": 0, "prices": 0, "skipped_plans": 0}
        with transaction.atomic():
            audiences = self._audiences(data)
            features = self._features(data, audiences, force, stats)
            for slug, spec in (data.get("plans") or {}).items():
                self._plan(slug, spec, features, force, stats)
            self._settings(data, force)
            FeatureFlag.objects.get_or_create(
                key="entitlements_enforced",
                defaults={"label": "Enforce plan limits", "is_enabled": False, "category": "payments",
                          "description": "When on, plan limits from the pricing catalogue are enforced server-side."},
            )
        self.stdout.write(self.style.SUCCESS(
            "Catalogue: {features} features, {plans} plans, {cells} matrix cells, {prices} prices (inactive) "
            "created; {skipped_plans} admin-edited plans skipped.".format(**stats)))

    @staticmethod
    def _audiences(data) -> dict[str, str]:
        seen: dict[str, set] = {}
        for spec in (data.get("plans") or {}).values():
            for key in (spec.get("features") or {}):
                seen.setdefault(key, set()).add(spec.get("audience", "individual"))
        return {k: (next(iter(v)) if len(v) == 1 else "both") for k, v in seen.items()}

    def _features(self, data, audiences, force, stats) -> dict[str, Feature]:
        out = {}
        for item in data.get("features") or []:
            key = item["key"]
            defaults = {
                "type": item.get("type", "bool"),
                "period": item.get("period", "none"),
                "enum_values": item.get("values", []),
                "audience": audiences.get(key, "both"),
                "label_en": _label(key),
                "label_ar": LABELS_AR.get(key, ""),
                "legacy_field": (item.get("maps_to") or "").replace("SubscriptionPlan.", ""),
            }
            obj, created = Feature.objects.get_or_create(key=key, defaults=defaults)
            if created:
                stats["features"] += 1
            elif not obj.label_ar and LABELS_AR.get(key):
                obj.label_ar = LABELS_AR[key]  # fill a blank Arabic label only, never overwrite one
                obj.save(update_fields=["label_ar", "updated_at"])
            if not created and force:
                for k, v in defaults.items():
                    if k == "label_ar" and obj.label_ar:
                        continue  # an Arabic label already there stays, even with --force
                    setattr(obj, k, v)
                obj.save()
            out[key] = obj
        return out

    def _plan(self, slug, spec, features, force, stats):
        name = spec.get("name") or {}
        plan, created = Plan.objects.get_or_create(slug=slug, defaults={
            "name_en": name.get("en", slug), "name_ar": name.get("ar", ""),
            "audience": spec.get("audience", "individual"),
            "is_public": False, "is_custom": slug.endswith("custom-template"),
            "sort": len(Plan.objects.filter(audience=spec.get("audience", "individual"))),
        })
        if created:
            stats["plans"] += 1
        elif plan.admin_edited and not force:
            stats["skipped_plans"] += 1
            return
        if plan.legacy_plan_id is None and slug in LEGACY_NAMES:
            legacy = SubscriptionPlan.objects.filter(name=LEGACY_NAMES[slug]).first()
            if legacy and not hasattr(legacy, "catalogue_plan"):
                plan.legacy_plan = legacy
                plan.save(update_fields=["legacy_plan", "updated_at"])
        for key, value in (spec.get("features") or {}).items():
            feat = features.get(key)
            if feat is None:
                continue
            cell, made = PlanFeature.objects.get_or_create(plan=plan, feature=feat, defaults={"value_json": value})
            if made:
                stats["cells"] += 1
            elif force and cell.value_json != value:
                cell.value_json = value
                cell.save(update_fields=["value_json", "updated_at"])
        for price in spec.get("prices") or []:
            if PlanPrice.objects.filter(plan=plan, interval=price["interval"]).exists():
                continue
            PlanPrice.objects.create(
                plan=plan, interval=price["interval"], amount=int(price["amount"]), version=1, is_active=False,
                package=Package.objects.filter(slug=price.get("slug")).first())
            stats["prices"] += 1

    def _settings(self, data, force):
        vat = data.get("vat")
        weights = data.get("ai_credit_weights")
        for key, value in (("vat", vat), ("ai_credit_weights", weights)):
            if value is None:
                continue
            row, created = PricingSetting.objects.get_or_create(key=key, defaults={"value_json": value})
            if force and not created:
                row.value_json = value
                row.save()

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
- One kill-switch row per catalogue feature (`catalogue_switches`), in the state the code has with no row: ON, except
  featured_jobs, priority_support and urgent_badge. A row that already exists is never touched. For example
  `daily_picks` was seeded OFF by core 0019 because the daily picks view read it with default=False; this command
  leaves that row as it is, so no existing switch changes.
"""
from __future__ import annotations

from pathlib import Path

import yaml
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.core.models import FeatureFlag, SubscriptionPlan
from apps.payments import catalogue_suggested as suggested
from apps.payments import catalogue_switches
from apps.payments.catalogue_labels import LABELS_AR, NEW_FEATURES, PLANNED_NOTES
from apps.payments.models import AddonSpec, Bundle, BundleItem, Feature, Package, Plan, PlanFeature, PlanPrice, PricingSetting, Promotion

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
        stats = {"features": 0, "plans": 0, "cells": 0, "prices": 0, "skipped_plans": 0, "promotions": 0, "addons": 0}
        with transaction.atomic():
            audiences = self._audiences(data)
            features = self._features(data, audiences, force, stats)
            for slug, spec in (data.get("plans") or {}).items():
                self._plan(slug, spec, features, force, stats)
            suggested.ensure_urgent_badge(Feature)
            catalogue_switches.ensure_all(Feature)
            stats["cells"] += suggested.apply_suggested(Plan, Feature, PlanFeature)
            stats["addons"] = suggested.ensure_addons(Package, AddonSpec)
            self._settings(data, force)
            self._sprint(data)
            self._promotions(data, force, stats)
            FeatureFlag.objects.get_or_create(
                key="entitlements_enforced",
                defaults={"label": "Enforce plan limits", "is_enabled": False, "category": "payments",
                          "description": "When on, plan limits from the pricing catalogue are enforced server-side."},
            )
            FeatureFlag.objects.get_or_create(
                key="promotions",
                defaults={"label": "Coupons, trials, referrals and student prices", "is_enabled": False,
                          "category": "payments",
                          "description": "When on, customers can use coupons, start trials, refer friends and verify as students."},
            )
        self.stdout.write(self.style.SUCCESS(
            "Catalogue: {features} features, {plans} plans, {cells} matrix cells, {prices} prices (inactive) "
            "and {promotions} promotions (inactive) created; {skipped_plans} admin-edited plans skipped.".format(**stats)))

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
                "label_en": NEW_FEATURES[key][2] if key in NEW_FEATURES else _label(key),
                "label_ar": LABELS_AR.get(key, ""),
                "description": PLANNED_NOTES.get(key, ""),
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
                    if k in ("label_ar", "description") and getattr(obj, k):
                        continue  # an Arabic label or description already there stays, even with --force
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
            currency = price.get("currency", "EGP")
            if PlanPrice.objects.filter(plan=plan, interval=price["interval"], currency=currency).exists():
                continue
            PlanPrice.objects.create(
                plan=plan, interval=price["interval"], amount=int(price["amount"]), currency=currency,
                version=1, is_active=False,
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
            elif key == "vat" and not created:
                merged = {**value, **row.value_json}  # add missing keys (display_mode, audience_override) only
                if merged != row.value_json:
                    row.value_json = merged
                    row.save()

    def _sprint(self, data):
        """The SPRINT bundle, INACTIVE. Skipped (not faked) when one of its packages does not exist yet."""
        spec = suggested.SPRINT
        if Bundle.objects.filter(slug=spec["slug"]).exists():
            return
        pkgs = [(Package.objects.filter(slug=slug).first(), qty) for slug, qty in spec["items"]]
        if any(p is None for p, _ in pkgs):
            self.stdout.write("SPRINT bundle skipped: a package it includes does not exist yet.")
            return
        bundle = Bundle.objects.create(slug=spec["slug"], name_en=spec["name_en"], name_ar=spec["name_ar"],
                                       price_amount=spec["price_amount"], is_active=False)
        for pkg, qty in pkgs:
            BundleItem.objects.create(bundle=bundle, package=pkg, quantity=qty)

    def _promotions(self, data, force, stats):
        """Promotions from the catalogue, ALWAYS inactive. An admin switches them on (with a second approver).

        `bundle` entries are not loaded here: a bundle needs add-on packages that do not exist yet.
        The referral entry becomes the `referral_program` setting, disabled.
        """
        for item in data.get("promotions") or []:
            if item.get("referral"):
                reward = item.get("reward") or {}
                value = {"enabled": False, "reward_plan": reward.get("plan", "individual-pro"),
                         "reward_months": int(reward.get("months", 1)), "both_sides": bool(item.get("both_sides", True)),
                         "yearly_cap_months": int(item.get("yearly_cap_months", 12))}
                row, created = PricingSetting.objects.get_or_create(key="referral_program", defaults={"value_json": value})
                if force and not created:
                    value["enabled"] = bool(row.value_json.get("enabled", False))  # --force never switches it on
                    row.value_json = value
                    row.save()
                continue
            kind = {"percent": "percent", "fixed": "fixed", "trial": "trial", "free_addon": "free_addon"}.get(item.get("type"))
            if kind is None or not item.get("code"):
                continue
            plan = Plan.objects.filter(slug=item["plan"]).first() if item.get("plan") else None
            fields = {
                "kind": kind, "value": int(item.get("days") if kind == "trial" else item.get("value", 0) or 0),
                "audience": item.get("audience", ""), "plan": plan, "months": int(item.get("months", 0)),
                "max_redemptions": int(item.get("max_redemptions", 0)), "per_user_limit": int(item.get("per_user", 1)),
                "requires": item.get("requires", ""), "addon_slug": item.get("addon", ""),
                "needs_payment_method": bool(item.get("card_required", False)),
            }
            promo, created = Promotion.objects.get_or_create(code=item["code"], defaults={**fields, "is_active": False})
            if created:
                stats["promotions"] += 1
            elif force:
                for k, v in fields.items():
                    setattr(promo, k, v)
                promo.save()  # is_active is left exactly as the admin set it

"""P02: owner approval of 2026-12-07 for the seeded plan values and prices (VAT 14% inclusive).

Data only. Nothing is created: a row is approved only where it exists and still equals the catalogue.
- Plan values: a cell still marked suggested_pending_owner_approval whose value equals catalogue_suggested.SUGGESTED
  becomes source "admin" (approved). A cell an admin edited already has source "admin" or another value: untouched.
- Prices: version 1 of a plan/interval that is still inactive, unapproved, created by nobody and equal to the amount in
  docs/kiro-plan/pricing/pricing_catalog.yaml (copied below, because the image has no docs folder; a test keeps the
  copy equal to the yaml) is approved by the system (no approver user) and switched on, like price_schedule.activate_price.
- VAT setting: 14, inclusive for all plans, unless an admin already saved it (updated_by set).
- One audit row (actor empty = system) lists the ids touched; the reverse reads it, so it undoes only this step.
Not touched: payments stay off, entitlements_enforced stays OFF, Plan.is_public, featured_jobs and priority_support.
"""
from django.db import migrations
from django.utils import timezone

REASON = "owner approval 2026-12-07"
ACTION = "pricing.approval.system_owner_2026_12_07"
UNDO_ACTION = "pricing.approval.system_owner_2026_12_07.undo"
SUGGESTED_SOURCE = "suggested_pending_owner_approval"
ADMIN_SOURCE = "admin"

# plan slug -> {interval: gross amount in piastres}, from pricing_catalog.yaml (custom template has no list price)
PRICES = {
    "individual-pro": {"month": 9900, "year": 99000},
    "individual-plus": {"month": 19900, "year": 199000},
    "employer-starter": {"month": 49900, "quarter": 134700, "year": 479000},
    "employer-growth": {"month": 149900, "quarter": 404700, "year": 1439000},
    "employer-scale": {"month": 499900, "quarter": 1349700, "year": 4799000},
}
VAT = {"rate_percent": 14, "display_mode": "inclusive",
       "audience_override": {"individual": "inclusive", "employer": "inclusive"}}


def _audit(apps, action, after):
    apps.get_model("core", "AuditEvent").objects.create(
        actor=None, actor_email="", action=action, target="pricing:catalogue", method="", path="",
        status_code=None, result="allowed", ip="", reason=REASON, before=None, after=after)


def forward(apps, schema_editor):
    from apps.payments.catalogue_suggested import SUGGESTED

    PlanFeature = apps.get_model("payments", "PlanFeature")
    PlanPrice = apps.get_model("payments", "PlanPrice")
    Package = apps.get_model("payments", "Package")
    PricingSetting = apps.get_model("payments", "PricingSetting")
    now = timezone.now()

    cells = []
    for cell in PlanFeature.objects.filter(source=SUGGESTED_SOURCE).select_related("plan", "feature"):
        want = SUGGESTED.get(cell.feature.key, {}).get(cell.plan.slug, None)
        if cell.plan.slug in SUGGESTED.get(cell.feature.key, {}) and cell.value_json == want \
                and type(cell.value_json) is type(want):
            cell.source = ADMIN_SOURCE
            cell.save(update_fields=["source", "updated_at"])
            cells.append(cell.pk)

    prices = []
    for slug, by_interval in PRICES.items():
        for interval, amount in by_interval.items():
            p = PlanPrice.objects.filter(plan__slug=slug, interval=interval, version=1, amount=amount, is_active=False,
                                         approved_at__isnull=True, created_by__isnull=True).first()
            if p is None:
                continue
            p.approved_at, p.is_active, p.valid_from, p.valid_to = now, True, now, None
            p.save(update_fields=["approved_at", "is_active", "valid_from", "valid_to", "updated_at"])
            if p.package_id:  # the SKU checkout sells
                Package.objects.filter(pk=p.package_id).update(price_amount=p.amount)
            prices.append(p.pk)

    vat = False
    row = PricingSetting.objects.filter(key="vat").first()
    if row is None:
        PricingSetting.objects.create(key="vat", value_json=dict(VAT))
        vat = True
    elif row.updated_by_id is None and row.value_json != VAT:
        row.value_json = dict(VAT)
        row.save()
        vat = True

    if cells or prices or vat:  # a fresh database has nothing to approve: no row
        _audit(apps, ACTION, {"cells": cells, "prices": prices, "vat_set": vat, "approved_by": None})


def reverse(apps, schema_editor):
    from apps.payments.catalogue_suggested import SUGGESTED

    AuditEvent = apps.get_model("core", "AuditEvent")
    PlanFeature = apps.get_model("payments", "PlanFeature")
    PlanPrice = apps.get_model("payments", "PlanPrice")
    now = timezone.now()
    cells, prices = [], []
    for ev in AuditEvent.objects.filter(action=ACTION).order_by("id"):
        after = ev.after or {}
        for pk in after.get("cells", []):
            cell = PlanFeature.objects.filter(pk=pk, source=ADMIN_SOURCE).select_related("plan", "feature").first()
            want = SUGGESTED.get(cell.feature.key, {}).get(cell.plan.slug) if cell else None
            if cell is not None and cell.value_json == want:  # an admin changed it since: leave it
                cell.source = SUGGESTED_SOURCE
                cell.save(update_fields=["source", "updated_at"])
                cells.append(pk)
        for pk in after.get("prices", []):
            p = PlanPrice.objects.filter(pk=pk, is_active=True, approved_at__isnull=False).first()
            if p is not None and PRICES.get(p.plan.slug, {}).get(p.interval) == p.amount and p.version == 1:
                p.approved_at, p.is_active, p.valid_to = None, False, now
                p.save(update_fields=["approved_at", "is_active", "valid_to", "updated_at"])
                prices.append(pk)
    _audit(apps, UNDO_ACTION, {"cells": cells, "prices": prices})


class Migration(migrations.Migration):

    dependencies = [
        ("payments", "0011_price_approved_at"),
        ("core", "0009_audit_event"),
    ]

    operations = [migrations.RunPython(forward, reverse)]

"""Spec 11 task 11: the catalogue features `rashid_reactions` and `rashid_cosmetics`, and their kill switches (OFF).

Data step only. Feature rows and switch rows are get_or_create: an admin's edit is never overwritten, and no
Package, Plan, PlanPrice or price is read or written. Plan matrix cells come from the seed command
(`apps/payments/catalogue_suggested.py`).
"""
from django.db import migrations

KEYS = ("rashid_reactions", "rashid_cosmetics")


def add(apps, schema_editor):
    from apps.payments.catalogue_labels import NEW_FEATURES

    Feature = apps.get_model("payments", "Feature")
    FeatureFlag = apps.get_model("core", "FeatureFlag")
    for key in KEYS:
        ftype, period, label_en, label_ar = NEW_FEATURES[key]
        Feature.objects.get_or_create(key=key, defaults={
            "type": ftype, "period": period, "label_en": label_en, "label_ar": label_ar,
            "audience": "individual", "enum_values": []})
        # OFF: Rashid shows nothing new to anyone until the owner turns it on in the admin (Feature flags).
        FeatureFlag.objects.get_or_create(key=key, defaults={
            "label": label_en, "category": "catalogue", "is_enabled": False,
            "description": "Kill switch for this catalogue feature. Off blocks it for everyone."})


class Migration(migrations.Migration):

    dependencies = [
        ("payments", "0017_entitlement_shadow_count"),
        ("core", "0025_ai_cost_lever_flags"),
    ]

    operations = [
        # Reverse is a no-op: rows may already be in a plan matrix or edited by an admin.
        migrations.RunPython(add, migrations.RunPython.noop),
    ]

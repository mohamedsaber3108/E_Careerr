"""Spec 11 task 11: the catalogue features `rashid_reactions` and `rashid_cosmetics`, and their kill switches (OFF).

Data step only. Feature rows and switch rows are get_or_create: an admin's edit is never overwritten, and no
Package, Plan, PlanPrice or price is read or written. The rows are written out here (not read from app code), so a
later edit of the label tables cannot change what a fresh database builds. Plan matrix cells come from the seed
command (`seed_pricing_catalog`, values in `apps/payments/catalogue_suggested.py`): until it has run, a plan has no
cell for these keys.
"""
from django.db import migrations

# key: (type, period, English label, Arabic label)
FEATURES = {
    "rashid_reactions": ("bool", "none", "Rashid reactions", "تفاعل رشيد مع نشاطك"),
    "rashid_cosmetics": ("bool", "none", "Rashid themes", "مظاهر رشيد"),
}


def add(apps, schema_editor):
    Feature = apps.get_model("payments", "Feature")
    FeatureFlag = apps.get_model("core", "FeatureFlag")
    for key, (ftype, period, label_en, label_ar) in FEATURES.items():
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
        # FeatureFlag.category exists since core 0003; no later core migration is needed.
        ("core", "0003_rule_featureflag_category_featureflag_employer_only_and_more"),
    ]

    operations = [
        # Reverse is a no-op: rows may already be in a plan matrix or edited by an admin.
        migrations.RunPython(add, migrations.RunPython.noop),
    ]

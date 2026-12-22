"""Spec 14 E2: the catalogue feature `daily_plan` and its kill switch (OFF).

Data step only. The feature row and the switch row are get_or_create: an admin's edit is never overwritten, and no
Package, Plan, PlanPrice or price is read or written. The rows are written out here (not read from app code), so a
later edit of the label tables cannot change what a fresh database builds. Plan matrix cells come from the seed
command (`seed_pricing_catalog`, values in `apps/payments/catalogue_suggested.py`).
"""
from django.db import migrations

KEY = "daily_plan"
LABEL_EN = "Daily plan"
LABEL_AR = "الخطة اليومية"


def add(apps, schema_editor):
    Feature = apps.get_model("payments", "Feature")
    FeatureFlag = apps.get_model("core", "FeatureFlag")
    Feature.objects.get_or_create(key=KEY, defaults={
        "type": "bool", "period": "none", "label_en": LABEL_EN, "label_ar": LABEL_AR,
        "audience": "individual", "enum_values": []})
    # OFF: nobody gets a daily plan until the owner turns it on in the admin (Feature flags).
    FeatureFlag.objects.get_or_create(key=KEY, defaults={
        "label": LABEL_EN, "category": "catalogue", "is_enabled": False,
        "description": "Kill switch for this catalogue feature. Off blocks it for everyone."})


class Migration(migrations.Migration):

    dependencies = [
        ("payments", "0019_job_trust_signals_feature"),
        # FeatureFlag.category exists since core 0003; no later core migration is needed.
        ("core", "0003_rule_featureflag_category_featureflag_employer_only_and_more"),
    ]

    operations = [
        # Reverse is a no-op: the row may already be in a plan matrix or edited by an admin.
        migrations.RunPython(add, migrations.RunPython.noop),
    ]

"""Spec 14 E4: the catalogue feature `company_insight` and its kill switch (OFF).

Data step only, get_or_create: an admin's edit is never overwritten, and no Package, Plan, PlanPrice or price is
read or written. Plan matrix cells come from the seed command (`seed_pricing_catalog`, values in
`apps/payments/catalogue_suggested.py`). Written in this app, not in a payments migration, so it cannot clash with
the payments migration numbers of other open pull requests.
"""
from django.db import migrations

KEY = "company_insight"
LABEL_EN = "Company insight card"
LABEL_AR = "بطاقة معلومات الشركة"


def add(apps, schema_editor):
    Feature = apps.get_model("payments", "Feature")
    FeatureFlag = apps.get_model("core", "FeatureFlag")
    Feature.objects.get_or_create(key=KEY, defaults={
        "type": "bool", "period": "none", "label_en": LABEL_EN, "label_ar": LABEL_AR,
        "audience": "individual", "enum_values": []})
    # OFF: nobody sees the card until the owner turns it on in the admin (Feature flags).
    FeatureFlag.objects.get_or_create(key=KEY, defaults={
        "label": LABEL_EN, "category": "catalogue", "is_enabled": False,
        "description": "Kill switch for this catalogue feature. Off blocks it for everyone."})


class Migration(migrations.Migration):

    dependencies = [
        ("jobs", "0027_trackercard_outcome_fields"),
        ("payments", "0020_daily_plan_feature"),
        ("core", "0003_rule_featureflag_category_featureflag_employer_only_and_more"),
    ]

    operations = [
        # Reverse is a no-op: the row may already be in a plan matrix or edited by an admin.
        migrations.RunPython(add, migrations.RunPython.noop),
    ]

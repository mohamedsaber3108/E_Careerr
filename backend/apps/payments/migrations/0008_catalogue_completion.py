"""Spec 07 catalogue completion: add the 11 features that exist in code but were missing, and mark the 4 planned ones.

Data step only. Feature rows are get_or_create; no Package, Plan, PlanPrice or price is read or written.
Plan matrix cells for the new features come from the seed command, not from here.
"""
from django.db import migrations

ENUM_VALUES = {"career_brain": ["basic", "full"]}


def add_features(apps, schema_editor):
    from apps.payments.catalogue_labels import NEW_FEATURES, PLANNED_NOTES

    Feature = apps.get_model("payments", "Feature")
    for key, (ftype, period, label_en, label_ar) in NEW_FEATURES.items():
        Feature.objects.get_or_create(key=key, defaults={
            "type": ftype, "period": period, "label_en": label_en, "label_ar": label_ar,
            "audience": "both" if key == "companies_directory" else "individual",
            "enum_values": ENUM_VALUES.get(key, []),
        })
    for key, note in PLANNED_NOTES.items():
        Feature.objects.filter(key=key, description="").update(description=note)  # blank descriptions only


class Migration(migrations.Migration):

    dependencies = [
        ("payments", "0007_promotion_rules"),
    ]

    operations = [
        # Reverse is a no-op: rows may already be in a plan matrix or edited by an admin.
        migrations.RunPython(add_features, migrations.RunPython.noop),
    ]

"""Switch for `?prefer_country=XX` on the job list: jobs in the visitor's country come first, none is hidden.

Starts OFF, so the order does not change on deploy. get_or_create: an admin's later edit is never overwritten.
"""
from django.db import migrations

KEY = "country_first_jobs"


def seed(apps, schema_editor):
    FeatureFlag = apps.get_model("core", "FeatureFlag")
    FeatureFlag.objects.get_or_create(
        key=KEY,
        defaults={
            "label": "Show jobs in the visitor's country first",
            "description": (
                "On: the job list puts jobs in the visitor's country first, then all the others. "
                "Off: newest first for everyone. No job is hidden either way."
            ),
            "category": "platform",
            "is_enabled": False,
        },
    )


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0026_education_practice_visible_flag"),
    ]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]

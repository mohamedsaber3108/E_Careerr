"""FT-25 step 2: one switch for the three practice pages (interviews, coding practice, assessments).

The switch starts OFF, so after this deploy the pages and every link to them are hidden for visitors.
Nothing is deleted and no data is touched. Turning the switch ON in the admin shows them again.
get_or_create: an admin's later edit is never overwritten.
"""
from django.db import migrations

KEY = "education_practice_visible"


def seed(apps, schema_editor):
    FeatureFlag = apps.get_model("core", "FeatureFlag")
    FeatureFlag.objects.get_or_create(
        key=KEY,
        defaults={
            "label": "Show practice pages (interviews, coding practice, assessments)",
            "description": (
                "On: the three practice pages and their links show. Off: they are hidden. "
                "Hiding does not delete anything."
            ),
            "category": "platform",
            "is_enabled": False,
        },
    )


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0025_ai_cost_lever_flags"),
    ]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]

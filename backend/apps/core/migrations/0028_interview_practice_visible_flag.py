"""Switch for the interview practice page alone. Interviews stay in E-Career; coding and learning tests belong to the
education site and keep their own switch (`education_practice_visible`).

Starts OFF. get_or_create: an admin's later edit is never overwritten.
"""
from django.db import migrations

KEY = "interview_practice_visible"


def seed(apps, schema_editor):
    FeatureFlag = apps.get_model("core", "FeatureFlag")
    FeatureFlag.objects.get_or_create(
        key=KEY,
        defaults={
            "label": "Show the interview practice page",
            "description": (
                "On: the interview practice page and its links show. Off: they are hidden. "
                "Coding practice and learning tests follow their own switch."
            ),
            "category": "platform",
            "is_enabled": False,
        },
    )


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0027_country_first_jobs_flag"),
    ]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]

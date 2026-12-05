"""The Government audience tile on the landing page is hidden until this switch is turned on."""
from django.db import migrations


def seed(apps, schema_editor):
    FeatureFlag = apps.get_model("core", "FeatureFlag")
    FeatureFlag.objects.get_or_create(
        key="government_audience",
        defaults={
            "label": "Government audience tile",
            "description": "Show the For Governments tile on the landing page (no destination page exists yet).",
            "category": "marketing",
            "is_enabled": False,
        },
    )


class Migration(migrations.Migration):
    dependencies = [("core", "0014_admin_user_note")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]

"""Spec 13 R6: the batch-AI switch. Off by default, so non-urgent jobs keep the live path until it is on."""
from django.db import migrations


def seed(apps, schema_editor):
    FeatureFlag = apps.get_model("core", "FeatureFlag")
    FeatureFlag.objects.get_or_create(
        key="ai_batch_jobs",
        defaults={
            "label": "Batch AI jobs",
            "description": "Non-urgent AI work uses the provider's cheaper batch API when it supports one; results can take up to 24 hours",
            "category": "ai",
            "is_enabled": False,
        },
    )


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0023_featureflag_maturity"),
        ("intelligence", "0012_ai_batch_job"),
    ]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
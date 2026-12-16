"""Spec 13 R5: semantic cache and auto-route switches. Both start OFF."""
from django.db import migrations


def seed(apps, schema_editor):
    FeatureFlag = apps.get_model("core", "FeatureFlag")
    for key, label, description in [
        ("ai_semantic_cache", "AI semantic cache", "Reuse a similar earlier answer for the same user"),
        ("ai_auto_route", "AI auto route", "Send chat, reasoning and fast tasks to the cheapest configured text route"),
    ]:
        FeatureFlag.objects.get_or_create(
            key=key,
            defaults={"label": label, "description": description, "category": "ai", "is_enabled": False},
        )


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0024_ai_batch_jobs_flag"),
        ("intelligence", "0013_ai_semantic_cache"),
    ]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
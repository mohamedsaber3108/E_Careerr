"""Spec 01 task 4: one row per kill switch the backend now enforces.

Existing rows are never changed. New rows start ON because the feature is already live,
except `checkout`: payments stay OFF until the owner turns them on (this switch AND PAYMENTS_ENABLED).
"""
from django.db import migrations

FLAGS = [
    ("scraping", "Job scraping", "Scheduled and manual source scraping", "ingestion"),
    ("rashid", "Rashid assistant", "Rashid chat and profile", "ai"),
    ("voice", "Voice interviews", "Spoken interview answers and audio", "ai"),
    ("recommendations", "Recommendations", "Personalised job recommendations", "matching"),
    ("assisted_apply", "Assisted apply", "Quick apply preparation and tracking", "apply"),
    ("checkout", "Checkout", "Paid checkout and payment sessions (also needs PAYMENTS_ENABLED)", "payments"),
    ("campaigns", "Campaigns", "Outreach campaigns", "growth"),
    ("admin_agent", "Admin AI assistant", "The admin copilot chat", "ai"),
]


def seed(apps, schema_editor):
    FeatureFlag = apps.get_model("core", "FeatureFlag")
    for key, label, description, category in FLAGS:
        FeatureFlag.objects.get_or_create(
            key=key,
            defaults={"label": label, "description": description, "category": category,
                      "is_enabled": key != "checkout"},
        )


class Migration(migrations.Migration):
    dependencies = [("core", "0011_feature_override")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]

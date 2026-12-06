"""Seed the switches that code reads (is_enabled / FeatureEnabled) but no migration created. All start OFF.

Already seeded elsewhere and left alone: scraping, rashid, voice, recommendations, assisted_apply, checkout,
campaigns, admin_agent (core 0012), government_audience (core 0015), rashid_brain (rashid 0004).
get_or_create: an existing row, whatever its state, is never changed.
"""
from django.db import migrations

FLAGS = [
    ("new_job_page", "New job page", "Job page v2 layout on the job detail screen", "jobs"),
    ("native_quick_apply", "Native quick apply", "One-click apply to jobs posted on E-Career with the chosen CV", "apply"),
    ("onboarding_wizard", "Onboarding wizard", "Goal-based onboarding wizard and instant report", "growth"),
    ("scraper_control_center", "Scraper control center", "Source console API and admin module", "ingestion"),
    ("analytics_console", "Analytics console", "Tracking and analytics admin console", "analytics"),
    ("promotions", "Promotions", "Coupons, promotions and bundles", "payments"),
    ("winback", "Win-back campaigns", "Win-back messages to lapsed users", "growth"),
    ("entitlements_enforced", "Entitlements enforced", "Enforce plan entitlements on gated features", "payments"),
    ("cms_console", "CMS console", "Admin content blocks and the public content endpoint", "marketing"),
]


def seed(apps, schema_editor):
    FeatureFlag = apps.get_model("core", "FeatureFlag")
    for key, label, description, category in FLAGS:
        FeatureFlag.objects.get_or_create(
            key=key,
            defaults={"label": label, "description": description, "category": category, "is_enabled": False},
        )


class Migration(migrations.Migration):
    dependencies = [("core", "0015_seed_government_audience_switch")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]

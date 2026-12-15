"""Spec 14 A5/T10: the `weekly_career_digest` switch, seeded OFF.

The weekly career digest never sent before (it imported a module that does not exist). Now that it works, the
first real send waits for the owner to turn this switch on after a test send. Additive only: one switch row;
get_or_create never changes an existing row.
"""

from django.db import migrations


def seed_switch(apps, schema_editor):
    FeatureFlag = apps.get_model("core", "FeatureFlag")
    FeatureFlag.objects.get_or_create(
        key="weekly_career_digest",
        defaults={"label": "Weekly career digest email / رسالة الملخص المهني الأسبوعية",
                  "description": ("Sends the weekly email with matching jobs, progress and a tip to job seekers "
                                  "who agreed to marketing email. | "
                                  "يرسل الرسالة الأسبوعية بالوظائف المناسبة والتقدم ونصيحة للباحثين عن عمل "
                                  "الذين وافقوا على الرسائل التسويقية."),
                  "category": "emails", "is_enabled": False,
                  "metadata": {"label_ar": "رسالة الملخص المهني الأسبوعية"}},
    )


class Migration(migrations.Migration):

    dependencies = [
        ("emails", "0005_center_hardening"),
        ("core", "0023_featureflag_maturity"),
    ]

    operations = [
        migrations.RunPython(seed_switch, migrations.RunPython.noop),
    ]

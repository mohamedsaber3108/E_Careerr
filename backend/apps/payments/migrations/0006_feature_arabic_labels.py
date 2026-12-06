"""Spec 07 task 12: fill blank Arabic feature labels from the catalogue translation. Blank ones only."""
from django.db import migrations


def fill_blank_arabic_labels(apps, schema_editor):
    from apps.payments.catalogue_labels import LABELS_AR

    Feature = apps.get_model("payments", "Feature")
    for key, label in LABELS_AR.items():
        Feature.objects.filter(key=key, label_ar="").update(label_ar=label)


class Migration(migrations.Migration):

    dependencies = [
        ("payments", "0005_subscriptions_grants_promotions"),
    ]

    operations = [
        # Reverse is a no-op: removing a translation would also remove ones an admin typed.
        migrations.RunPython(fill_blank_arabic_labels, migrations.RunPython.noop),
    ]

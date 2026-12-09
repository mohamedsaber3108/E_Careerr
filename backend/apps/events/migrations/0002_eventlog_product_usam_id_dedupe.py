from django.db import migrations, models


class Migration(migrations.Migration):
    """SHC-17: one event schema. Additive: new columns are nullable or have a default."""

    dependencies = [
        ("events", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="eventlog",
            name="product",
            field=models.CharField(db_index=True, default="career", max_length=30),
        ),
        migrations.AddField(
            model_name="eventlog",
            name="usam_id",
            field=models.UUIDField(blank=True, db_index=True, null=True),
        ),
        migrations.AddField(
            model_name="eventlog",
            name="dedupe_key",
            field=models.CharField(blank=True, max_length=150, null=True),
        ),
        migrations.AddField(
            model_name="eventlog",
            name="consent_purpose",
            field=models.CharField(blank=True, default="", max_length=30),
        ),
        migrations.AddConstraint(
            model_name="eventlog",
            constraint=models.UniqueConstraint(
                condition=models.Q(("dedupe_key__isnull", False)),
                fields=("product", "dedupe_key"),
                name="events_log_product_dedupe_uniq",
            ),
        ),
    ]

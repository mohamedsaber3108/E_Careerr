from django.db import migrations, models


class Migration(migrations.Migration):
    """Additive: where a built knowledge document comes from, and a hash of its source (spec 05 R2.1)."""

    dependencies = [
        ("rashid", "0005_rules_and_memory"),
    ]

    operations = [
        migrations.AddField(
            model_name="knowledgedocument",
            name="source_key",
            field=models.CharField(blank=True, db_index=True, max_length=200),
        ),
        migrations.AddField(
            model_name="knowledgedocument",
            name="source_hash",
            field=models.CharField(blank=True, max_length=64),
        ),
        migrations.AddConstraint(
            model_name="knowledgedocument",
            constraint=models.UniqueConstraint(
                condition=models.Q(("source_key", ""), _negated=True),
                fields=("source_key", "language"), name="uniq_kb_doc_source_language",
            ),
        ),
    ]

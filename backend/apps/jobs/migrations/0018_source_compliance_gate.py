from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("jobs", "0017_additive_quality_states"),
    ]

    operations = [
        migrations.AddField(
            model_name="source",
            name="compliance_note",
            field=models.TextField(
                blank=True, default="",
                help_text="Why scraping this source is permitted (ToS/legal basis)",
            ),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="source",
            name="robots_checked_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="source",
            name="robots_allowed",
            field=models.BooleanField(
                blank=True, null=True,
                help_text="Result of the last robots.txt check for this source's crawl path",
            ),
        ),
    ]

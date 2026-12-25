from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("assessment", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="skillbadge",
            name="hidden_at",
            field=models.DateTimeField(blank=True, help_text="Set when no passed attempt supports the badge", null=True),
        ),
    ]

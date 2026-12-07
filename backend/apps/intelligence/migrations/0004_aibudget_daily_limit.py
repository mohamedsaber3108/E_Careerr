from django.db import migrations, models


class Migration(migrations.Migration):
    """Additive: an optional daily AI budget limit. Null (the default) means no daily limit."""

    dependencies = [
        ("intelligence", "0003_aiusage_staff"),
    ]

    operations = [
        migrations.AddField(
            model_name="aibudget",
            name="daily_limit_usd",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True),
        ),
    ]

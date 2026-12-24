"""Price versions are counted per currency, so a dollar price stands beside the Egyptian one. Wider constraint only."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("payments", "0021_monthly_report_feature"),
    ]

    operations = [
        migrations.RemoveConstraint(model_name="planprice", name="payments_planprice_unique_version"),
        migrations.AddConstraint(
            model_name="planprice",
            constraint=models.UniqueConstraint(fields=("plan", "interval", "currency", "version"),
                                               name="payments_planprice_unique_ccy_version"),
        ),
    ]

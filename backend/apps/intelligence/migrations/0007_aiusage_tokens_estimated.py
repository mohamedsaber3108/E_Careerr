from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("intelligence", "0006_aigatewayconfig_no_pii_mode")]

    operations = [
        migrations.AddField(
            model_name="aiusage",
            name="tokens_estimated",
            field=models.BooleanField(default=False),
        ),
    ]

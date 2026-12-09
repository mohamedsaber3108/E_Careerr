from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("intelligence", "0005_admin_cp_ai2"),
    ]

    operations = [
        migrations.AddField(
            model_name="aigatewayconfig",
            name="no_pii_mode",
            field=models.BooleanField(default=False),
        ),
    ]

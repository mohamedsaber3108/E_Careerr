from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0022_merge_20261208_0049")]

    operations = [
        migrations.AddField(
            model_name="featureflag",
            name="maturity",
            field=models.CharField(
                choices=[("concept", "Concept"), ("beta", "Beta"), ("live", "Live")],
                default="live", max_length=10,
                help_text="How finished the feature is. The public site shows a Beta label for beta features.",
            ),
        ),
    ]

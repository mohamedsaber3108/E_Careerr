from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("emails", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="emaillog",
            name="mail_type",
            field=models.CharField(blank=True, default="", max_length=50),
        ),
    ]

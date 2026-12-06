from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("employers", "0008_employerteammember_invite_email_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="employerprofile",
            name="verification_rejected_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="employerprofile",
            name="verification_decision_note",
            field=models.CharField(blank=True, max_length=500),
        ),
    ]

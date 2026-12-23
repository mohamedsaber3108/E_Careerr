"""FT-18: the monthly career report email. Adds the template type and the template row, and the switch (OFF).

The row only points at the page template `monthly_career_report.html`, so editing the file edits the email.
get_or_create: a row an admin made or edited is never overwritten. Nothing is sent: the `monthly_report_email`
switch starts OFF, and the test command `send_test_monthly_report` sends one message to a staff account only.
"""
from django.db import migrations, models

NAME = "Monthly career report (Arabic and English)"
SUBJECT = "تقريرك المهني الشهري · Your monthly career report"
TEXT = (
    "مرحبًا {{ user_name }}، تقريرك المهني الشهري جاهز. افتح {{ platform_url }}/app/dashboard لرؤيته.\n\n"
    "Hi {{ user_name }}, your monthly career report is ready. Open {{ platform_url }}/app/dashboard to see it."
)


def add_template_and_switch(apps, schema_editor):
    EmailTemplate = apps.get_model("emails", "EmailTemplate")
    if not EmailTemplate.objects.filter(template_type="monthly_career_report").exists():
        EmailTemplate.objects.get_or_create(name=NAME, defaults={
            "template_type": "monthly_career_report", "subject": SUBJECT,
            "html_body": '{% include "monthly_career_report.html" %}', "text_body": TEXT, "is_active": True})
    FeatureFlag = apps.get_model("core", "FeatureFlag")
    FeatureFlag.objects.get_or_create(
        key="monthly_report_email",
        defaults={"label": "Monthly career report email / رسالة التقرير المهني الشهري",
                  "description": ("Sends the monthly career report to job seekers who agreed to marketing email. "
                                  "Needs the monthly_report switch on too. | "
                                  "يرسل التقرير المهني الشهري للباحثين عن عمل الذين وافقوا على الرسائل التسويقية. "
                                  "يحتاج أيضًا إلى تشغيل مفتاح التقرير الشهري."),
                  "category": "emails", "is_enabled": False,
                  "metadata": {"label_ar": "رسالة التقرير المهني الشهري"}},
    )


class Migration(migrations.Migration):

    dependencies = [
        ('emails', '0007_weekly_career_digest_template'),
        ('core', '0023_featureflag_maturity'),
    ]

    operations = [
        migrations.AlterField(
            model_name='emailtemplate',
            name='template_type',
            field=models.CharField(choices=[('welcome', 'Welcome Email'), ('job_alert', 'Job Alert'), ('weekly_digest', 'Weekly Digest'), ('weekly_career_digest', 'Weekly Career Digest'), ('monthly_career_report', 'Monthly Career Report'), ('employer_application', 'Employer: New Application'), ('employer_url_dead', 'Employer: Dead Apply URL'), ('re_engagement', 'Re-engagement Email'), ('password_reset', 'Password Reset')], max_length=30),
        ),
        # Reverse is a no-op: the row may have been edited or have send statistics.
        migrations.RunPython(add_template_and_switch, migrations.RunPython.noop),
    ]

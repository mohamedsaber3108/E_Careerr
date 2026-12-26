"""Upgrade 2026-12: catalogue rows for the new features, and their switches (all OFF).

Data step only: no plan value, price or package is read or written. get_or_create keeps every admin edit.
"""
from django.db import migrations

# key, type, period, audience, English label, Arabic label
FEATURES = [
    ("auto_send", "bool", "none", "individual", "Rashid applies for you on E-Career jobs", "رشيد يقدم مكانك على وظايف المنصة"),
    ("job_tasks_active", "limit", "none", "employer", "Jobs with a hiring task at once", "وظايف عليها مهمة توظيف في نفس الوقت"),
    ("task_ai_drafts", "limit", "month", "employer", "Hiring tasks drafted by Rashid", "مهام توظيف يكتبها رشيد"),
    ("hire_plans_active", "limit", "none", "employer", "New-hire plans at once", "خطط استقبال موظفين في نفس الوقت"),
    ("application_desk", "limit", "month", "individual", "Application kits prepared by Rashid", "تقديمات يجهزها رشيد"),
    ("job_tracks", "limit", "none", "individual", "Job tracks at once", "مسارات وظيفية في نفس الوقت"),
    ("follow_up_messages", "bool", "none", "individual", "Follow-up message after applying", "رسالة متابعة بعد التقديم"),
    ("daily_plan_size", "number", "none", "individual", "Jobs in the daily plan", "وظائف في خطة اليوم"),
    ("match_reason_views", "limit", "month", "individual", "Matches with the reason", "ترشيحات مع السبب"),
    ("job_alerts_count", "limit", "none", "individual", "Job alerts", "تنبيهات الوظائف"),
    ("chance_filter", "bool", "none", "individual", "Do I have a chance", "هل عندي فرصة"),
    ("interview_company", "bool", "none", "individual", "Interview for a specific company", "مقابلة على شركة بعينها"),
    ("profile_bilingual", "bool", "none", "individual", "Profile in Arabic and English", "بروفايل عربي وإنجليزي"),
    ("profile_viewers", "bool", "none", "individual", "Who viewed your profile", "مين شاف بروفايلك"),
    ("credits_rollover", "limit", "month", "individual", "Unused credits carried over", "رصيد يترحل للشهر الجاي"),
    ("next_door_steps", "number", "none", "individual", "Skills that open more jobs", "مهارات تفتحلك وظايف أكتر"),
    ("search_doctor", "bool", "none", "individual", "Weekly search check-up with one thing to try", "كشف أسبوعي على بحثك وخطوة واحدة تجربها"),
    ("early_access", "bool", "none", "individual", "Early access", "تجربة الجديد بدري"),
]
SWITCHES = [
    ("plans_v2", "New plans page data", "On: the plans page is grouped and leaves out features that are switched off."),
    ("pricing_home_section", "Plans on the home page", "On: the home page shows the plan cards."),
    ("pricing_moments", "Offer a plan at a win", "On: Rashid may offer a plan after a success, at most once a day."),
]


def add(apps, schema_editor):
    Feature = apps.get_model("payments", "Feature")
    FeatureFlag = apps.get_model("core", "FeatureFlag")
    for key, ftype, period, audience, en, ar in FEATURES:
        Feature.objects.get_or_create(key=key, defaults={
            "type": ftype, "period": period, "audience": audience, "label_en": en, "label_ar": ar, "enum_values": []})
        FeatureFlag.objects.get_or_create(key=key, defaults={
            "label": en, "category": "catalogue", "is_enabled": False,
            "description": "Kill switch for this catalogue feature. Off blocks it for everyone."})
    for key, label, description in SWITCHES:
        FeatureFlag.objects.get_or_create(key=key, defaults={
            "label": label, "category": "payments", "is_enabled": False, "description": description})


class Migration(migrations.Migration):
    dependencies = [
        ("payments", "0023_plan_changes_and_page_order"),
        ("core", "0028_interview_practice_visible_flag"),
    ]

    operations = [migrations.RunPython(add, migrations.RunPython.noop)]

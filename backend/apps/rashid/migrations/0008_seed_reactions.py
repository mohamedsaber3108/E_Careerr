"""Spec 11 task 3: seed reaction rules (all INACTIVE), their AR/EN messages and the caps row.

Additive only. get_or_create never changes a row an admin already edited. Nothing reacts until an admin turns a
rule on (and the reaction engine, task 4, exists).
"""
from django.db import migrations

# name: (event, expression, body_state, message_key, cooldown seconds, celebration)
RULES = {
    "CV uploaded": ("cv_uploaded", "proud", "celebrating", "cv-uploaded", 86400, True),
    "Applied to a job": ("apply_redirected", "celebrating", "celebrating", "applied", 600, True),
    "Saved a job": ("job_saved", "happy", "reacting", "job-saved", 1800, False),
    "Search tip (at most daily)": ("search_performed", "curious", "reacting", "search-tip", 86400, False),
    "Onboarding step done": ("onboarding_step_completed", "encouraging", "reacting", "onboarding-step", 300, False),
    "Interview practice started": ("interview_started", "encouraging", "greeting", "interview-good-luck", 3600, False),
    "CV tailored": ("cv_tailored", "proud", "reacting", "cv-tailored", 1800, False),
    "Plan activated": ("payment_verified", "celebrating", "celebrating", "plan-welcome", 86400, True),
}

# key: (English, Arabic MSA, Egyptian or None)
MESSAGES = {
    "cv-uploaded": ("Your CV is in. I'll use it to find jobs that fit you.",
                    "وصلت السيرة الذاتية. سأستخدمها لإيجاد وظائف مناسبة.",
                    "السي في وصلت! هدوّر على شغل مناسب."),
    "applied": ("Application sent. Good luck! It's on your applications board.",
                "تم إرسال الطلب. بالتوفيق! هو الآن في لوحة الطلبات.",
                "الطلب اتبعت! بالتوفيق، وهو دلوقتي في لوحة الطلبات."),
    "job-saved": ("Saved. You can find it in your saved jobs.",
                  "تم الحفظ في قائمة الوظائف المحفوظة.",
                  None),
    "search-tip": ("Tip: add a city or remote to narrow the list.",
                   "نصيحة: إضافة مدينة أو العمل عن بُعد تضيّق النتائج.",
                   None),
    "onboarding-step": ("Nice, one step done.",
                        "ممتاز، اكتملت خطوة جديدة.",
                        "حلو، خلصنا خطوة."),
    "interview-good-luck": ("Take your time. I'm here if you need a hint.",
                            "لا داعي للعجلة. أنا هنا إن لزم تلميح.",
                            None),
    "cv-tailored": ("Your CV now matches this job better.",
                    "أصبحت السيرة الذاتية أنسب لهذه الوظيفة.",
                    None),
    "plan-welcome": ("Welcome to your new plan.",
                     "أهلاً وسهلاً في الباقة الجديدة.",
                     None),
    "struggle-offer": ("Stuck on this step? I can help.",
                       "هل أساعدك في هذه الخطوة؟",
                       "عايزني أساعدك في الخطوة دي؟"),
}


def seed(apps, schema_editor):
    Rule = apps.get_model("rashid", "RashidReactionRule")
    Message = apps.get_model("rashid", "RashidReactionMessage")
    Config = apps.get_model("rashid", "RashidReactionConfig")
    if not Config.objects.exists():
        Config.objects.create()
    for key, (en, ar, eg) in MESSAGES.items():
        Message.objects.get_or_create(key=key, language="en", dialect="", defaults={"text": en})
        Message.objects.get_or_create(key=key, language="ar", dialect="", defaults={"text": ar})
        if eg:
            Message.objects.get_or_create(key=key, language="ar", dialect="egyptian", defaults={"text": eg})
    for name, (event, expression, body, key, cooldown, celebration) in RULES.items():
        Rule.objects.get_or_create(name=name, defaults={
            "event": event, "expression": expression, "body_state": body, "message_key": key,
            "cooldown_seconds": cooldown, "is_celebration": celebration, "is_active": False})


class Migration(migrations.Migration):

    dependencies = [
        ("rashid", "0007_reaction_tables"),
    ]

    operations = [
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]

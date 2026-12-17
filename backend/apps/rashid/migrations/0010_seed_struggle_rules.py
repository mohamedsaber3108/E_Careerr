"""Spec 11 task 6 (R5): two more seed rules, for a stuck form step and for a client error. Both start INACTIVE.

Additive only. get_or_create never changes a row an admin already edited.
"""
from django.db import migrations

# name: (event, expression, body_state, message_key, cooldown seconds, celebration)
RULES = {
    "Stuck on a step": ("step_stuck", "concerned", "reacting", "struggle-offer", 600, False),
    "Error on a step": ("client_error", "empathetic", "reacting", "error-offer", 600, False),
}

# key: (English, Arabic MSA, Egyptian)
MESSAGES = {
    "error-offer": ("Something went wrong. Want me to help?",
                    "حدث خطأ ما. هل أساعدك؟",
                    "حصلت مشكلة. تحب أساعدك؟"),
}


def seed(apps, schema_editor):
    Rule = apps.get_model("rashid", "RashidReactionRule")
    Message = apps.get_model("rashid", "RashidReactionMessage")
    for key, (en, ar, eg) in MESSAGES.items():
        Message.objects.get_or_create(key=key, language="en", dialect="", defaults={"text": en})
        Message.objects.get_or_create(key=key, language="ar", dialect="", defaults={"text": ar})
        Message.objects.get_or_create(key=key, language="ar", dialect="egyptian", defaults={"text": eg})
    for name, (event, expression, body, key, cooldown, celebration) in RULES.items():
        Rule.objects.get_or_create(name=name, defaults={
            "event": event, "expression": expression, "body_state": body, "message_key": key,
            "cooldown_seconds": cooldown, "is_celebration": celebration, "is_active": False})


class Migration(migrations.Migration):

    dependencies = [
        ("rashid", "0009_reaction_rule_talk_ttl_season"),
    ]

    operations = [
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]

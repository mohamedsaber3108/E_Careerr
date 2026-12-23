"""The user's own Rashid choices and what Rashid uses to react (spec 11 task 7, R6 and R7).

GET   /rashid/reactions/prefs/   the saved choices (or the defaults), the allowed values, and "what Rashid knows"
PATCH /rashid/reactions/prefs/   change any of the choices below; only the signed-in user's own row is touched

Choices: enabled, talkativeness (silent, helpful, chatty), position (start, end), size (s, m, l), voice, dialect
(msa, egyptian, gulf), cosmetic_theme, muted_categories.

"What Rashid knows" lists the event categories Rashid's rules react to, with the cookie-consent purpose each one needs,
whether the person granted it, and whether they switched the category off. Nothing here shows event contents.
Rules for the values:
  - muted_categories may hold only categories that exist in the event taxonomy;
  - a cosmetic theme needs the `rashid_cosmetics` catalogue feature for this user and must be a theme of an active
    season; an empty value (no theme) is always allowed;
  - voice can be switched on only while the `voice_interviews` feature is on (it is off today).
"""
from django.db import transaction
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.analytics.taxonomy import EVENTS, SERVER_EVENTS
from apps.core.flags import FeatureEnabled, is_enabled
from apps.core.role_views import _fail, _ok
from apps.rashid import reactions
from apps.rashid.models import RashidReactionPrefs, RashidReactionRule, RashidSeason
from apps.rashid.models_reactions import DIALECTS

VOICE_SWITCH = "voice_interviews"
FIELDS = ("enabled", "talkativeness", "position", "size", "voice", "dialect", "cosmetic_theme", "muted_categories")

# Plain names for the categories, in both languages. A category without a name here shows its key.
CATEGORY_LABELS = {
    "user": {"en": "Pages you visit and steps you take", "ar": "الصفحات التي تزورها والخطوات التي تتخذها"},
    "search": {"en": "Your searches", "ar": "عمليات البحث"},
    "job": {"en": "Jobs you view, save or apply to", "ar": "الوظائف التي تشاهدها أو تحفظها أو تتقدم لها"},
    "ai": {"en": "Your chats with Rashid", "ar": "محادثاتك مع رشيد"},
}


def _all_events() -> dict:
    return {**EVENTS, **SERVER_EVENTS}


def known_categories() -> set[str]:
    return {spec.category for spec in _all_events().values()}


def _active_themes() -> set[str]:
    return {t for t in RashidSeason.objects.filter(is_active=True).values_list("theme", flat=True) if t}


def what_rashid_knows(user, prefs) -> list[dict]:
    """The categories of the events Rashid's rules use, with consent and the person's own switch."""
    events = _all_events()
    used = {}  # category -> {purpose, active}
    for rule in RashidReactionRule.objects.only("event", "is_active"):
        spec = events.get(rule.event)
        if spec is None:
            continue
        row = used.setdefault(spec.category, {"purpose": spec.purpose, "active": False})
        row["active"] = row["active"] or rule.is_active
    # The struggle events are watched in the browser, whether or not a rule is active yet.
    for name in ("step_stuck", "client_error"):
        spec = events.get(name)
        if spec is not None:
            used.setdefault(spec.category, {"purpose": spec.purpose, "active": False})
    muted = set(prefs.muted_categories or [])
    out = []
    for category in sorted(used):
        label = CATEGORY_LABELS.get(category, {"en": category, "ar": category})
        out.append({
            "category": category,
            "label_en": label["en"],
            "label_ar": label["ar"],
            "purpose": used[category]["purpose"],
            "consent_granted": reactions.has_consent(user, used[category]["purpose"]),
            "in_use": used[category]["active"],
            "muted": category in muted,
        })
    return out


def _payload(user) -> dict:
    prefs = reactions.prefs_for(user)
    return {
        "prefs": {name: getattr(prefs, name) for name in FIELDS},
        "options": {
            "talkativeness": [v for v, _ in RashidReactionPrefs.TALK],
            "position": [v for v, _ in RashidReactionPrefs.POSITIONS],
            "size": [v for v, _ in RashidReactionPrefs.SIZES],
            "dialect": [v for v, _ in DIALECTS],
            "cosmetic_themes": sorted(_active_themes()) if reactions.entitled(user, reactions.COSMETICS) else [],
        },
        "voice_available": bool(is_enabled(VOICE_SWITCH, user=user, default=False)),
        "reactions_enabled": bool(is_enabled(reactions.SWITCH, user=user, default=False)),
        "knows": what_rashid_knows(user, prefs),
    }


def _bad(field: str, message: str):
    return _fail(message, "invalid_choice", 400, field=field)


class ReactionPrefsView(APIView):
    permission_classes = [IsAuthenticated, FeatureEnabled("rashid")]

    def get(self, request):
        return _ok(_payload(request.user))

    def patch(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        unknown = set(data) - set(FIELDS)
        if unknown:
            return _bad(sorted(unknown)[0], "This setting does not exist.")
        user = request.user
        clean = {}
        for name in ("enabled", "voice"):
            if name in data:
                if not isinstance(data[name], bool):
                    return _bad(name, "Use true or false.")
                clean[name] = data[name]
        for name, choices in (
            ("talkativeness", [v for v, _ in RashidReactionPrefs.TALK]),
            ("position", [v for v, _ in RashidReactionPrefs.POSITIONS]),
            ("size", [v for v, _ in RashidReactionPrefs.SIZES]),
            ("dialect", [v for v, _ in DIALECTS]),
        ):
            if name in data:
                if data[name] not in choices:
                    return _bad(name, "This value is not allowed.")
                clean[name] = data[name]
        if "muted_categories" in data:
            value = data["muted_categories"]
            if not isinstance(value, list) or not all(isinstance(c, str) for c in value) or len(value) > 20:
                return _bad("muted_categories", "Send a list of category names.")
            if not set(value) <= known_categories():
                return _bad("muted_categories", "One of the categories does not exist.")
            clean["muted_categories"] = sorted(set(value))
        if "cosmetic_theme" in data:
            theme = data["cosmetic_theme"]
            if not isinstance(theme, str) or len(theme) > 40:
                return _bad("cosmetic_theme", "This value is not allowed.")
            if theme and not (reactions.entitled(user, reactions.COSMETICS) and theme in _active_themes()):
                return _bad("cosmetic_theme", "This theme is not available on your plan right now.")
            clean["cosmetic_theme"] = theme
        if clean.get("voice") is True and not is_enabled(VOICE_SWITCH, user=user, default=False):
            return _bad("voice", "Voice is not available yet.")
        with transaction.atomic():
            prefs, _ = RashidReactionPrefs.objects.get_or_create(user=user)
            for name, value in clean.items():
                setattr(prefs, name, value)
            prefs.save()
        return _ok(_payload(user))

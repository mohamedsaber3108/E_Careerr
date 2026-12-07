"""
Rashid composer (spec 05): builds the extra prompt sections for one turn and the citation trailer.
Everything here is behind the `rashid_brain` switch, which is OFF until the admin turns it on.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import structlog

from apps.core.flags import is_enabled
from apps.rashid.brain import knowledge, memory, rules

logger = structlog.get_logger()
FLAG = "rashid_brain"


def brain_enabled(user=None) -> bool:
    return is_enabled(FLAG, user=user, default=False)


def language_of(text: str, ui_language: str = "") -> str:
    from apps.rashid.brain.language import detect

    return detect(text, ui_language)


@dataclass
class Turn:
    """What the brain contributes to one reply."""
    language: str = "en"
    passages: list = field(default_factory=list)
    rules: list = field(default_factory=list)
    prompt_extra: str = ""

    def with_sources(self, reply: str) -> str:
        return reply + knowledge.citation_trailer(self.passages, self.language)


def compose(user, user_message: str, mode: str = "general", language: str = "") -> Turn:
    """Prompt sections and sources for this turn. Never raises: the brain failing must not stop a reply."""
    turn = Turn(language=language or language_of(user_message))
    if not brain_enabled(user):
        return turn
    try:
        state = rules.build_state(user, user_message, turn.language, mode)
        turn.rules = rules.select(state, audience=state["user"]["role"])
        turn.passages = knowledge.search(user_message, language=turn.language)
        turn.prompt_extra = (rules.rules_block(turn.rules) + memory.memory_block(user)
                             + knowledge.passages_block(turn.passages))
    except Exception:
        logger.exception("rashid_brain_compose_failed")
    return turn


# ─── No-key mode (spec 05 task 5) ─────────────────────────────────────────────

NEXT_STEPS = {
    "no_cv": ("Build your CV in the resume builder first. Everything else works better with it.",
              "ابدأ ببناء سيرتك الذاتية في منشئ السير الذاتية. كل الخطوات الأخرى تنجح أكثر بوجودها."),
    "no_target": ("Add your target role and skills in your Rashid profile so advice can fit you.",
                  "أضف الوظيفة المستهدفة ومهاراتك في ملفك مع رشيد ليناسبك النصح."),
    "interview": ("Practise with a mock interview from the Interviews page.",
                  "تدرّب بمقابلة تجريبية من صفحة المقابلات."),
    "cv": ("Open your CV and check it against the guide above, one section at a time.",
           "افتح سيرتك الذاتية وراجعها على الدليل أعلاه قسماً قسماً."),
    "jobs": ("Search for jobs that match your target role and set a job alert.",
             "ابحث عن وظائف تناسب هدفك الوظيفي وفعّل تنبيه وظائف."),
}
# compared after knowledge.normalise (alef, ya, ta marbuta, diacritics, tatweel folded)
_INTERVIEW_WORDS = ("interview", "مقابله", "انترفيو", "انترفيوه")
_CV_WORDS = ("cv", "resume", "سيره", "سي في")


def model_configured() -> bool:
    """True when some model can answer: an admin route for chat, or server credentials for Bedrock."""
    from apps.intelligence import gateway

    if gateway.enabled() and gateway.resolve("chat") is not None:
        return True
    try:
        from apps.intelligence.bedrock_client import credential_source

        return credential_source() not in ("none", "unknown")
    except Exception:
        return False


def next_steps(state: dict, message: str, language: str) -> list[str]:
    idx = 0 if language == "en" else 1
    low = knowledge.normalise(message or "")
    keys = []
    if not state["user"]["has_cv"]:
        keys.append("no_cv")
    if not state["user"]["has_target_role"]:
        keys.append("no_target")
    if any(w in low for w in _INTERVIEW_WORDS):
        keys.append("interview")
    if state["user"]["has_cv"] and any(w in low for w in _CV_WORDS):
        keys.append("cv")
    keys.append("jobs")
    return [NEXT_STEPS[k][idx] for k in dict.fromkeys(keys)][:3]


def offline_answer(user, user_message: str, mode: str = "general", language: str = "") -> str:
    """An answer built only from the knowledge base and the user's state. Same sources, no model."""
    language = language or language_of(user_message)
    state = rules.build_state(user, user_message, language, mode)
    passages = knowledge.search(user_message, language=language, limit=3)
    ar = language == "ar"
    parts = []
    if passages:
        parts.append("هذا ما يقوله دليلنا:" if ar else "Here is what our guides say:")
        for p in passages:
            text = p.text if len(p.text) <= 500 else p.text[:500].rsplit(" ", 1)[0] + "…"
            parts.append(f"{knowledge.defang(p.title)}\n{knowledge.defang(text)}")
    else:
        parts.append("لم أجد دليلاً يخص سؤالك في قاعدة المعرفة. جرّب السؤال عن السيرة الذاتية أو المقابلات أو الرواتب أو المهارات."
                     if ar else
                     "I did not find a guide for this question in the knowledge base. Try asking about your CV, "
                     "interviews, salaries or skills.")
    steps = next_steps(state, user_message, language)
    parts.append(("الخطوات التالية:" if ar else "Next steps:") + "\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1)))
    return "\n\n".join(parts) + knowledge.citation_trailer(passages, language)

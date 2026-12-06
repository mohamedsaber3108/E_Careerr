"""
Rashid dynamic rules (spec 05 task 3). Staff write "condition -> instruction" rules in the admin. At each turn the
conditions are evaluated with the shared evaluator in apps/core/rule_engine.py against the user's state.

State fields a condition can use (dot paths):
  user.role, user.has_cv, user.has_profile, user.onboarding_complete, user.has_target_role, user.skills_count,
  user.message_count, message.language, message.text, conversation.mode
"""
from __future__ import annotations

import structlog

from apps.core.rule_engine import ConditionEvaluator
from apps.rashid.models import RashidRule

logger = structlog.get_logger()

STATE_FIELDS = {
    "user.role", "user.has_cv", "user.has_profile", "user.onboarding_complete", "user.has_target_role",
    "user.skills_count", "user.message_count", "message.language", "message.text", "conversation.mode",
}
GROUP_OPS = {"ALL", "ANY", "NOT"}
MAX_DEPTH = 4
MAX_RULES_PER_TURN = 8


def validate_condition(cond, depth: int = 0) -> str | None:
    """None when the tree is valid, else a sentence that tells the admin what to fix."""
    if cond in (None, {}, []):
        return None
    if not isinstance(cond, dict):
        return "A condition must be an object."
    if depth > MAX_DEPTH:
        return f"Conditions are nested too deeply (limit {MAX_DEPTH})."
    op = cond.get("operator", "ALL")
    if op in GROUP_OPS:
        subs = cond.get("conditions", [])
        if not isinstance(subs, list) or (op == "NOT" and len(subs) != 1):
            return "ALL and ANY need a list of conditions; NOT needs exactly one."
        for s in subs:
            if (msg := validate_condition(s, depth + 1)):
                return msg
        return None
    if op not in ConditionEvaluator.COMPARISON_OPS:
        return f"Unknown operator: {op}."
    if cond.get("field") not in STATE_FIELDS:
        return "Unknown field: " + str(cond.get("field")) + ". Use one of: " + ", ".join(sorted(STATE_FIELDS)) + "."
    return None


# Arabic (MSA and colloquial) words mapped to the English keywords staff write in rule conditions, so a rule
# written once fires for Arabic messages too. Keys are compared after knowledge.normalise.
ARABIC_KEYWORDS = {
    "سلوك": "behavioural behavioral",
    "ستار": "STAR",
    "موقف": "tell me about a time",
    "احكي لي عن مره": "tell me about a time",
    "حدثني عن مره": "tell me about a time",
    "راتب": "salary",
    "مرتب": "salary",
    "سيره ذاتيه": "cv",
    "سي في": "cv",
    "مقابله": "interview",
    "انترفيو": "interview",
}


def rule_text(message: str) -> str:
    """The message as rules see it: the original text plus the English keywords of any Arabic terms in it."""
    from apps.rashid.brain.knowledge import normalise

    norm = normalise(message or "")
    extra = [en for ar, en in ARABIC_KEYWORDS.items() if ar in norm]
    return (message or "") + (" " + " ".join(dict.fromkeys(extra)) if extra else "")


def build_state(user, message: str = "", language: str = "en", mode: str = "general", **override) -> dict:
    """The facts rules are judged on. Counts and flags only; no CV text, no message history."""
    state = {
        "user": {"role": getattr(user, "role", "") or "", "has_cv": False, "has_profile": False,
                 "onboarding_complete": False, "has_target_role": False, "skills_count": 0, "message_count": 0},
        "message": {"language": language, "text": rule_text(message)},
        "conversation": {"mode": mode},
    }
    if user is not None and getattr(user, "pk", None):
        try:
            state["user"]["has_cv"] = user.resumes.exists()
            profile = getattr(user, "rashid_profile", None)
            if profile:
                state["user"].update(
                    has_profile=True, onboarding_complete=bool(profile.onboarding_complete),
                    has_target_role=bool((profile.target_role or "").strip()),
                    skills_count=len(profile.skills) if isinstance(profile.skills, list) else 0)
            from apps.rashid.models import RashidMessage

            state["user"]["message_count"] = RashidMessage.objects.filter(
                conversation__user=user, role="user").count()
        except Exception:
            logger.exception("rashid_rules_state_failed")
    for group, values in override.items():
        state.setdefault(group, {}).update(values)
    return state


def select(state: dict, audience: str = "", language: str = "") -> list[RashidRule]:
    """Active rules whose audience, language and condition fit this turn, highest priority first."""
    language = language or state["message"]["language"]
    chosen = []
    for rule in RashidRule.objects.filter(is_active=True):
        if rule.audience != "all" and audience and rule.audience != audience:
            continue
        if rule.language not in ("any", language):
            continue
        try:
            if not ConditionEvaluator(state).evaluate(rule.condition or {}):
                continue
        except Exception:
            logger.warning("rashid_rule_condition_failed", rule=rule.pk)
            continue
        chosen.append(rule)
    return chosen[:MAX_RULES_PER_TURN]


def rules_block(rules: list[RashidRule]) -> str:
    if not rules:
        return ""
    lines = "\n".join(f"{i}. {r.instruction.strip()}" for i, r in enumerate(rules, 1))
    return "\n\nPLATFORM RULES (set by the platform team; follow them in this reply):\n" + lines

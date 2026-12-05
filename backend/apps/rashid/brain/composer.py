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


def language_of(text: str) -> str:
    return "ar" if any("\u0600" <= ch <= "\u06FF" for ch in (text or "")) else "en"


@dataclass
class Turn:
    """What the brain contributes to one reply."""
    language: str = "en"
    passages: list = field(default_factory=list)
    rules: list = field(default_factory=list)
    prompt_extra: str = ""

    def with_sources(self, reply: str) -> str:
        return reply + knowledge.citation_trailer(self.passages, self.language)


def compose(user, user_message: str, mode: str = "general") -> Turn:
    """Prompt sections and sources for this turn. Never raises: the brain failing must not stop a reply."""
    turn = Turn(language=language_of(user_message))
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

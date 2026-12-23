"""
The reply `emotion` field (spec 11 R18, docs/rashid/AI_PERSONALITY_GUIDE.md).

The model may end its reply with one tag, `[[emotion:encouraging]]`. This module is the only place that reads it:
  - the tag is cut out of the text, wherever it sits, so a person never sees it;
  - the name is checked against the fixed list below (the same 12 names as `RASHEED_EXPRESSIONS` in the front end;
    a test keeps the two lists equal); an unknown or missing name becomes `neutral`;
  - the model can only choose a FACE. The body state (thinking, speaking, error) always comes from the real flow.
Pure Python: no model call, no setting, no I/O.
"""
from __future__ import annotations

import re

EXPRESSIONS: tuple[str, ...] = (
    "neutral", "happy", "encouraging", "focused",
    "curious", "proud", "concerned", "celebrating", "sleepy", "alert", "empathetic", "thinking",
)
DEFAULT_EMOTION = "neutral"

# Any `[[emotion: name]]` anywhere in the text. The name part is short and plain on purpose.
_TAG = re.compile(r"[ \t]*\[\[\s*emotion\s*:\s*([^\]\n]{0,40}?)\s*\]\][ \t]*", re.IGNORECASE)


def validate_emotion(value: object) -> str:
    """A known expression name, lower-cased; anything else (None, a number, an unknown word) is `neutral`."""
    if isinstance(value, str):
        name = value.strip().lower()
        if name in EXPRESSIONS:
            return name
    return DEFAULT_EMOTION


def split_emotion_tag(text: str) -> tuple[str, str | None]:
    """The reply without any emotion tag, and the validated emotion of the LAST tag (None when there was no tag)."""
    if not text or "[[" not in text:
        return text, None
    found = _TAG.findall(text)
    if not found:
        return text, None
    clean = _TAG.sub("", text).rstrip()
    return clean, validate_emotion(found[-1])


def emotion_directive(language: str) -> str:
    """The one line added to the model prompt when the emotion field is on. It asks for a face, never a body state."""
    names = ", ".join(EXPRESSIONS)
    if language == "ar":
        return (f"\n\nEMOTION: At the very end of your reply, on the same line, add one tag [[emotion:NAME]] where NAME is "
                f"exactly one of: {names}. Choose the face that matches the meaning of your reply. Write the tag in "
                f"English letters. Do not mention the tag.")
    return (f"\n\nEMOTION: At the very end of your reply add one tag [[emotion:NAME]] where NAME is exactly one of: "
            f"{names}. Choose the face that matches the meaning of your reply. Do not mention the tag.")

"""Token estimate for the calls where the provider reports no usage (AI-09). No dependency.

The old rule was len(text) // 4. That fits English, but Arabic letters cost about 2 to 2.5 per token on current
models, so Arabic text was under-counted by up to half. Per-script rule, one factor per script:

    Arabic script (letters, marks, presentation forms)  1 token per 2.25 characters
    everything else (Latin, digits, spaces, punctuation) 1 token per 4 characters

These are planning factors, not a tokenizer. Rows built from them are flagged AIUsage.tokens_estimated.
The provider's own count is always preferred.
"""
from __future__ import annotations

import contextvars
import math

ARABIC_CHARS_PER_TOKEN = 2.25
OTHER_CHARS_PER_TOKEN = 4.0

_ARABIC_RANGES = ((0x0600, 0x06FF), (0x0750, 0x077F), (0x08A0, 0x08FF), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF))


def _is_arabic(ch: str) -> bool:
    o = ord(ch)
    return any(lo <= o <= hi for lo, hi in _ARABIC_RANGES)


def estimate_tokens(text: str) -> int:
    """Estimated token count, at least 1 for non-empty text, 0 for empty."""
    if not text:
        return 0
    arabic = sum(1 for ch in text if _is_arabic(ch))
    other = len(text) - arabic
    return max(1, math.ceil(arabic / ARABIC_CHARS_PER_TOKEN + other / OTHER_CHARS_PER_TOKEN))


class Tally:
    """Tokens of the AI calls made since `start_tally()` in this request. Mutable on purpose: asyncio tasks and
    sync_to_async threads copy the context, so only a shared object lets the agent's inner calls report back."""

    def __init__(self) -> None:
        self.tokens_in = 0
        self.tokens_out = 0
        self.estimated = False
        self.calls = 0

    @property
    def total(self) -> int:
        return self.tokens_in + self.tokens_out

    def add(self, tin: int, tout: int, estimated: bool) -> None:
        self.tokens_in += tin
        self.tokens_out += tout
        self.estimated = self.estimated or estimated
        self.calls += 1


_tally: contextvars.ContextVar[Tally | None] = contextvars.ContextVar("ai_token_tally", default=None)


def start_tally() -> Tally:
    t = Tally()
    _tally.set(t)
    return t


def add_to_tally(tin: int, tout: int, estimated: bool) -> None:
    t = _tally.get()
    if t is not None:
        t.add(tin, tout, estimated)

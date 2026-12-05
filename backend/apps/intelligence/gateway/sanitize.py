"""Keep keys out of messages, logs and audit rows."""
from __future__ import annotations

import re

_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{10,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{8,}"),
    re.compile(r"(?i)(x-api-key|api[_-]?key|authorization)[\"'=: ]+[A-Za-z0-9._\-]{8,}"),
    re.compile(r"AKIA[0-9A-Z]{12,}"),
]


def scrub(text: object, secrets: tuple[str, ...] = (), limit: int = 300) -> str:
    """Remove the exact secrets and anything that looks like a key, then cut the length."""
    out = str(text)
    for s in secrets:
        if s and len(s) >= 4:
            out = out.replace(s, "[key]")
    for p in _PATTERNS:
        out = p.sub("[key]", out)
    return out[:limit]

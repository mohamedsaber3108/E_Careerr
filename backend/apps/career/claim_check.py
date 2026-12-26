"""Catch invented facts in a tailored CV or letter before the person sees it (spec 18 R2).

Compares the draft with the person's own source text. It finds what a language model most often makes up: numbers,
years and tools. It cannot judge meaning, so a clean result is "nothing obvious", not "true".
"""
from __future__ import annotations

import re

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789.,")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def _numbers(text: str) -> set[str]:
    found = set()
    for raw in _NUMBER.findall((text or "").translate(_DIGITS)):
        value = raw.replace(",", "")
        if value.count(".") == 1:
            value = value.rstrip("0").rstrip(".")
        found.add(value)
    return found


def new_facts(draft: str, sources: list[str], allowed: list[str] = ()) -> dict:
    """{"numbers": [...], "skills": [...]} that are in the draft and in none of the sources.

    `allowed` holds text the draft may repeat without a source, such as the job title and the company name. The job's
    own requirements are NOT allowed: copying them into a CV as if the person had them is the mistake to catch.
    """
    from apps.skills.lexicon import find

    known = "\n".join([*sources, *allowed])
    known_skills = {f["skill"] for f in find(known)}
    return {
        "numbers": sorted(_numbers(draft) - _numbers(known)),
        "skills": sorted({f["skill"] for f in find(draft)} - known_skills),
    }

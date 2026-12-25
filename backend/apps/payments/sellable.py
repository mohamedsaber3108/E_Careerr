"""Is a catalogue feature working now? A plan never advertises one that is not.

live     its switch is on, and so is every switch it depends on
partial  the same, but the switch marks the feature as beta or concept
off      its switch, or one it depends on, is off
"""
from __future__ import annotations

from apps.core.models import FeatureFlag

LIVE, PARTIAL, OFF = "live", "partial", "off"

# feature key -> other switches that must be on, because the page behind the feature follows them
NEEDS: dict[str, tuple[str, ...]] = {
    "interview_practice_text": ("interview_practice_visible",),
    "voice_interviews": ("interview_practice_visible",),
    "interview_company": ("interview_practice_visible",),
    "assessments": ("education_practice_visible",),
    "coding_practice": ("education_practice_visible",),
    "daily_plan_size": ("daily_plan",),
}


def states(keys) -> dict[str, str]:
    """State of many features with one query."""
    keys = list(keys)
    wanted = set(keys) | {n for k in keys for n in NEEDS.get(k, ())}
    rows = {f.key: f for f in FeatureFlag.objects.filter(key__in=wanted)}

    def on(key: str, default: bool) -> bool:
        row = rows.get(key)
        return default if row is None else bool(row.is_enabled)

    out = {}
    for key in keys:
        if not on(key, True) or not all(on(n, False) for n in NEEDS.get(key, ())):
            out[key] = OFF
        elif key in rows and rows[key].maturity != FeatureFlag.MATURITY_LIVE:
            out[key] = PARTIAL
        else:
            out[key] = LIVE
    return out


def state(key: str) -> str:
    return states([key])[key]

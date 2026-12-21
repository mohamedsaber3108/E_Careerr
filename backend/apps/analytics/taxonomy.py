"""
Product event taxonomy (spec 08, task 2).

One registry of the client-reportable events. Each entry lists the allowed
property keys (required and optional), the cookie-consent purpose that must
be granted before the event is stored, and the EventLog category.

Rules enforced by ``validate_event``:
  * unknown event names are rejected;
  * only registered property keys are accepted (so there is no place for
    email, phone, CV text or other free-text PII);
  * values are scalars (str, int, float, bool) and strings are length capped.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from apps.legal.consent_purposes import ANALYTICS, FUNCTIONAL  # catalogue ids, values unchanged

MAX_BATCH = 20
MAX_STR_LEN = 100
MAX_PROPS = 10

# Defence in depth: never accepted even if someone adds them to a spec later.
FORBIDDEN_KEYS = frozenset({
    "email", "phone", "name", "first_name", "last_name", "address",
    "cv_text", "resume_text", "text", "message", "content", "query_text",
    "password", "token",
})


@dataclass(frozen=True)
class EventSpec:
    category: str
    purpose: str
    required: frozenset = frozenset()
    optional: frozenset = frozenset()
    target_key: str = ""  # property used as EventLog.target_id


def _spec(category, purpose, required=(), optional=(), target_key=""):
    return EventSpec(category, purpose, frozenset(required), frozenset(optional), target_key)


EVENTS: dict[str, EventSpec] = {
    "page_view": _spec("user", ANALYTICS, ["page"], ["referrer_type"], "page"),
    "search_performed": _spec("search", ANALYTICS, ["results_count"], ["has_filters", "sort"]),
    "job_viewed": _spec("job", ANALYTICS, ["job_id"], ["source"], "job_id"),
    "job_saved": _spec("job", ANALYTICS, ["job_id"], ["source"], "job_id"),
    "apply_clicked": _spec("job", ANALYTICS, ["job_id"], ["mode", "source"], "job_id"),
    "apply_redirected": _spec("job", ANALYTICS, ["job_id"], ["mode"], "job_id"),
    "recommendation_clicked": _spec("job", ANALYTICS, ["job_id"], ["position", "surface"], "job_id"),
    "cv_uploaded": _spec("user", FUNCTIONAL, [], ["file_type", "size_kb"]),
    "cv_tailored": _spec("ai", FUNCTIONAL, [], ["job_id"], "job_id"),
    "rashid_message_sent": _spec("ai", FUNCTIONAL, [], ["surface"]),
    "interview_started": _spec("ai", FUNCTIONAL, [], ["mode"]),
    "upgrade_clicked": _spec("user", ANALYTICS, ["feature"], [], "feature"),
    "upgrade_viewed": _spec("user", ANALYTICS, ["feature"], ["reason"], "feature"),
    "onboarding_step_completed": _spec("user", FUNCTIONAL, ["step"], ["total_steps"], "step"),
    # Spec 11 R5: the browser says a person stayed on one form step too long, or that a screen failed. `step` is
    # a short step key (a route or form-step name) and never a field value; `seconds` is the time on the step.
    # Analytics purpose, like the browser's own track() gate: time on a step is behaviour, so one consent rule
    # covers the client and the server.
    "step_stuck": _spec("user", ANALYTICS, ["step"], ["seconds"], "step"),
    "client_error": _spec("user", ANALYTICS, ["step"], ["surface"], "step"),
    # P09: first stage of the payment funnel, reported by the public pricing page.
    "pricing_viewed": _spec("user", ANALYTICS, [], ["audience"]),
}

# P09: payment funnel events written by the SERVER after it has seen the fact (order created, gateway
# confirmed, entitlement on). They are NOT in EVENTS: the browser can never report them, so the funnel cannot
# be faked from the client. The emitter (apps/payments/funnel.py) still honours the analytics consent purpose.
SERVER_EVENTS: dict[str, EventSpec] = {
    "checkout_started": _spec("user", ANALYTICS, ["package"], ["amount", "currency", "provider", "kind"], "package"),
    "payment_verified": _spec("user", ANALYTICS, ["package"], ["amount", "currency", "provider"], "package"),
    "entitlement_activated": _spec("user", ANALYTICS, ["package"], ["kind"], "package"),
}


class TaxonomyError(ValueError):
    pass


def validate_event(name, properties) -> tuple[EventSpec, dict]:
    """Return (spec, clean_properties) or raise TaxonomyError."""
    spec = EVENTS.get(name) if isinstance(name, str) else None
    if spec is None:
        raise TaxonomyError("unknown_event")
    if properties is None:
        properties = {}
    if not isinstance(properties, dict) or len(properties) > MAX_PROPS:
        raise TaxonomyError("invalid_properties")
    allowed = spec.required | spec.optional
    clean = {}
    for key, value in properties.items():
        if not isinstance(key, str) or key.lower() in FORBIDDEN_KEYS or key not in allowed:
            raise TaxonomyError("property_not_allowed")
        if isinstance(value, bool) or isinstance(value, (int, float)):
            clean[key] = value
        elif isinstance(value, str) and len(value) <= MAX_STR_LEN:
            clean[key] = value
        else:
            raise TaxonomyError("invalid_value")
    if not spec.required <= clean.keys():
        raise TaxonomyError("missing_property")
    if name in STRUGGLE_EVENTS:
        _check_struggle(clean)
    return spec, clean


# Spec 11 R5. The step is a short route-like key, never free text (a name or an id typed by a modified client
# would be stored). The client builds it the same way (frontend/src/lib/struggle.ts).
STRUGGLE_EVENTS = frozenset({"step_stuck", "client_error"})
# Up to 3 segments of 32 characters (a-z, 0-9, "_", "-"): 3 x 32 + 2 slashes = 98, inside MAX_STR_LEN, so a key
# the browser builds never fails the whole batch. No run of 5 or more digits: an id or a phone number typed by a
# modified client is not a step. `fullmatch`, because `$` would also accept a trailing newline.
STEP_PATTERN = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}(?:/[a-z0-9][a-z0-9_-]{0,31}){0,2}")
DIGIT_RUN = re.compile(r"\d{5}")
SURFACES = frozenset({"page", "boundary"})
MAX_STEP_SECONDS = 3600


def _check_struggle(clean: dict) -> None:
    step = str(clean.get("step", ""))
    if not STEP_PATTERN.fullmatch(step) or DIGIT_RUN.search(step):
        raise TaxonomyError("invalid_value")
    seconds = clean.get("seconds")
    if seconds is not None and (isinstance(seconds, bool) or not isinstance(seconds, (int, float))
                                or not 0 <= seconds <= MAX_STEP_SECONDS):
        raise TaxonomyError("invalid_value")
    if "surface" in clean and clean["surface"] not in SURFACES:
        raise TaxonomyError("invalid_value")

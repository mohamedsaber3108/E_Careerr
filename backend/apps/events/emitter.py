"""
Event emission system.

Usage:
    from apps.events.emitter import emit

    emit(
        event_type="job_viewed",
        category="job",
        user=request.user,
        target_type="job",
        target_id=str(job.id),
        data={"source": "search_results"},
        request=request,
    )

Personal data kept per event: when a request is passed, the client IP address (first X-Forwarded-For entry or
REMOTE_ADDR), the user agent (500 characters) and the session key are stored with the event, next to the user id.
They are personal data. No job deletes them automatically yet: a retention period is an owner decision and, once set, needs a scheduled task that blanks `ip_address` and
`user_agent` on old rows. Pass no `request` where the address is not needed.
"""
from __future__ import annotations

import structlog
from typing import Any

logger = structlog.get_logger()


# Person-identifying or free-text keys never reach the event log, whatever a caller passes (spec 08 R2.1).
PII_KEYS = frozenset({
    "email", "candidate_email", "invitee_email", "candidate_name", "first_name", "last_name", "full_name",
    "phone", "message", "text", "content", "cv_text", "resume_text", "filename", "note", "password", "token",
})

# "name" can be a person's name or a harmless label (a skill, a feature, a filter). It is dropped for every event
# type except these, where it is a label by design; an unknown or new event type loses it (privacy first).
NAME_IS_LABEL_EVENTS = frozenset({
    "skill_added", "skill_verified", "skill_removed", "learning_started", "learning_completed", "goal_set",
    "goal_updated", "goal_completed", "search_filter_applied", "scraper_run_started", "scraper_run_completed",
    "scraper_run_failed", "verification_completed", "verification_rejected", "sync_typesense_completed",
    "daily_liveness_completed", "employer_job_posted", "employer_job_updated", "employer_job_closed",
    "ai_model_called", "recommendation_shown", "recommendation_clicked", "recommendation_dismissed",
})


def pii_keys_for(event_type: str = "") -> frozenset:
    return PII_KEYS if event_type in NAME_IS_LABEL_EVENTS else PII_KEYS | {"name"}


def scrub_event_data(data, event_type: str = ""):
    """A copy of `data` without the PII keys of `event_type`, in nested dicts and in lists of dicts too.
    The dropped key names (never values) are logged at debug level so a legitimate field that vanishes can be seen."""
    dropped: set = set()
    out = _scrub(data, pii_keys_for(event_type), dropped)
    if dropped:
        logger.debug("event_pii_keys_dropped", event_type=event_type, keys=sorted(dropped))
    return out if isinstance(out, dict) else (out or {})


def _scrub(value, keys, dropped):
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if str(k).lower() in keys:
                dropped.add(str(k).lower())
            else:
                out[k] = _scrub(v, keys, dropped)
        return out
    if isinstance(value, (list, tuple)):
        return [_scrub(v, keys, dropped) for v in value]
    return value


def emit(
    event_type: str,
    category: str = "user",
    user=None,
    target_type: str = "",
    target_id: str = "",
    data: dict[str, Any] | None = None,
    request=None,
    product: str = "career",
    dedupe_key: str | None = None,
    consent_purpose: str = "",
):
    """
    Emit an event. Non-blocking — writes to DB via Celery task.

    `dedupe_key` (unique per product) makes a repeated emit write one row only. `consent_purpose` is an id from
    apps/legal/consent_purposes.py. `usam_id` is filled from the user's stable id.

    For high-frequency events in hot paths, use emit_async() instead.
    """
    from apps.events.tasks import write_event

    session_id, ip_address, user_agent = _request_context(request)
    user_id, usam_id = _user_ids(user)

    write_event.delay(
        event_type=event_type,
        category=category,
        user_id=user_id,
        target_type=target_type,
        target_id=target_id,
        data=scrub_event_data(data, event_type),
        session_id=session_id,
        ip_address=ip_address,
        user_agent=user_agent,
        product=product,
        usam_id=usam_id,
        dedupe_key=dedupe_key,
        consent_purpose=consent_purpose,
    )

    logger.debug(
        "event_emitted",
        event_type=event_type,
        user_id=user_id,
        target_type=target_type,
        target_id=target_id,
    )


def emit_sync(
    event_type: str,
    category: str = "user",
    user=None,
    target_type: str = "",
    target_id: str = "",
    data: dict[str, Any] | None = None,
    request=None,
    product: str = "career",
    dedupe_key: str | None = None,
    consent_purpose: str = "",
):
    """Emit an event synchronously (for critical events that must not be lost). Same fields as emit()."""
    from apps.events.tasks import store_event

    session_id, ip_address, user_agent = _request_context(request)
    user_id, usam_id = _user_ids(user)

    store_event(
        event_type=event_type,
        category=category,
        user_id=user_id,
        target_type=target_type,
        target_id=target_id,
        data=scrub_event_data(data, event_type),
        session_id=session_id,
        ip_address=ip_address,
        user_agent=user_agent,
        product=product,
        usam_id=usam_id,
        dedupe_key=dedupe_key,
        consent_purpose=consent_purpose,
    )


def _request_context(request):
    if not request:
        return "", None, ""
    return (request.session.session_key or "", _get_client_ip(request),
            request.META.get("HTTP_USER_AGENT", "")[:500])


def _user_ids(user):
    """(user id, stable USAM id as text). usam_id is the account's `uuid`; None when there is no signed-in user."""
    if user and hasattr(user, "id") and user.is_authenticated:
        uid = getattr(user, "uuid", None)
        return user.id, str(uid) if uid else None
    return None, None


def _get_client_ip(request) -> str | None:
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")

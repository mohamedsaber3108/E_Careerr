"""Server-side product events for the funnel (spec 08 R2.2, "tracking from first login").

Emitted on the server where the action happens, so an ad blocker or a declined cookie banner cannot drop
them. Every property is an id or an enum: no text, no e-mail, no file name. Each function never raises, so
tracking cannot break the action it records.
"""
from __future__ import annotations

import logging

from apps.events import types as T
from apps.legal.consent_purposes import ANALYTICS
from apps.events.emitter import emit

logger = logging.getLogger(__name__)


def allowed(user) -> bool:
    """The user's own tracking choice (latest cookie-consent snapshot, apps/legal). An explicit refusal of the
    analytics purpose stops these events. With no choice recorded yet they are kept (first-party funnel from the
    first sign-in); set ANALYTICS_SERVER_EVENTS_REQUIRE_CONSENT = True to require an explicit yes instead."""
    from django.conf import settings

    try:
        from apps.legal.models import CookieConsent

        latest = CookieConsent.objects.filter(user_id=user.pk).order_by("-created_at").first()
    except Exception:
        return True
    if latest is None:
        return not getattr(settings, "ANALYTICS_SERVER_EVENTS_REQUIRE_CONSENT", False)
    return (latest.categories or {}).get(ANALYTICS) is True


def _emit(event_type, category, user, target_type="", target_id="", data=None, request=None, dedupe_key=None):
    if user is None or not allowed(user):
        return
    try:
        emit(event_type=event_type, category=category, user=user, target_type=target_type,
             target_id=str(target_id)[:100], data=data or {}, request=request,
             dedupe_key=dedupe_key, consent_purpose=ANALYTICS)
    except Exception:
        logger.exception("product event %s failed", event_type)


def first_login(user, request=None) -> bool:
    """Emit `first_login` when this account has no earlier sign-in event. Call before the sign-in event itself."""
    from apps.events.models import EventLog

    try:
        if EventLog.objects.filter(user_id=user.pk, event_type__in=(T.USER_LOGGED_IN, T.FIRST_LOGIN)).exists():
            return False
    except Exception:
        return False
    _emit(T.FIRST_LOGIN, "user", user, "user", user.pk, {"role": getattr(user, "role", "")}, request,
          dedupe_key=f"first_login:{user.pk}")
    return True


def profile_completed(user) -> None:
    _emit(T.PROFILE_COMPLETED, "user", user, "user", user.pk, dedupe_key=f"profile_completed:{user.pk}")


def interview_started(user, session, request=None) -> None:
    _emit(T.INTERVIEW_SESSION_STARTED, "ai", user, "interview", session.pk,
          {"interview_type": session.interview_type, "difficulty": session.difficulty}, request)


def interview_completed(user, session, score=None, request=None) -> None:
    data = {"interview_type": session.interview_type}
    if isinstance(score, (int, float)):
        data["score_band"] = "high" if score >= 75 else "mid" if score >= 50 else "low"
    _emit(T.INTERVIEW_SESSION_COMPLETED, "ai", user, "interview", session.pk, data, request)


def cover_letter_generated(user, job, version=1, request=None) -> None:
    _emit(T.COVER_LETTER_GENERATED, "ai", user, "job", job.pk, {"version": int(version)}, request)


def cv_tailored(user, job, request=None) -> None:
    _emit(T.CV_TAILORED, "ai", user, "job", job.pk, {"source": "server"}, request)


def job_dismissed(user, job, surface, request=None) -> None:
    _emit(T.JOB_DISMISSED, "job", user, "job", job.pk, {"surface": str(surface)[:30]}, request)


UPGRADE_EVENT_WINDOW = 3600  # one upgrade_prompt_shown per user and feature per hour


def upgrade_prompt_shown(user, feature, reason, request=None) -> None:
    # A client that retries a gated call must not write one event per retry.
    from django.core.cache import cache

    try:
        if not cache.add(f"upgrade-prompt-event:{getattr(user, 'pk', '')}:{str(feature)[:60]}", 1, UPGRADE_EVENT_WINDOW):
            return
    except Exception:
        logger.exception("upgrade prompt throttle failed")
    _emit(T.UPGRADE_PROMPT_SHOWN, "user", user, "feature", feature, {"reason": str(reason or "")[:30]}, request)


def rashid_message(user, conversation_id, text, channel="ws") -> None:
    _emit(T.AI_MESSAGE_SENT, "ai", user, "conversation", conversation_id,
          {"chars": len(text or ""), "channel": channel})

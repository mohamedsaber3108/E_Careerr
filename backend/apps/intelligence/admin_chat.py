"""Admin assistant history and feedback (master spec 11.2). One row per message, kept per staff user, readable only by
that user, removed after ADMIN_CHAT_RETENTION_DAYS (default 90). Keys are scrubbed before saving."""
from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from apps.intelligence.gateway.sanitize import scrub
from apps.intelligence.models import AdminChatMessage

MAX_TEXT = 4000


def retention_days() -> int:
    return max(1, int(getattr(settings, "ADMIN_CHAT_RETENTION_DAYS", 90)))


def purge_old(now=None) -> int:
    cutoff = (now or timezone.now()) - timedelta(days=retention_days())
    return AdminChatMessage.objects.filter(created_at__lt=cutoff).delete()[0]


def record_turn(user, question: str, answer: str, *, module: str = "", record: str = "", approvals=None):
    """Save the question and the answer. Returns the assistant row (its id is what feedback refers to)."""
    purge_old()
    AdminChatMessage.objects.create(user=user, role="user", text=scrub(question, limit=MAX_TEXT),
                                    module=module[:80], record=record[:120])
    sources = [{"type": "approval_request", "id": a.get("id"), "status": a.get("status")} for a in (approvals or [])]
    return AdminChatMessage.objects.create(user=user, role="assistant", text=scrub(answer, limit=MAX_TEXT),
                                           module=module[:80], record=record[:120], sources=sources)


def history(user, limit: int = 100):
    rows = list(AdminChatMessage.objects.filter(user=user).order_by("-created_at", "-id")[:limit])
    return list(reversed(rows))


def set_feedback(user, message_id: int, value: int, note: str = "") -> bool:
    """Thumbs up (1) or down (-1) on one of the user's own assistant answers. False when it is not theirs."""
    if value not in (1, -1):
        return False
    return bool(AdminChatMessage.objects.filter(pk=message_id, user=user, role="assistant")
                .update(feedback=value, feedback_note=scrub(note, limit=300)))


def feedback_summary() -> dict:
    from django.db.models import Count, Q

    return AdminChatMessage.objects.filter(role="assistant").aggregate(
        up=Count("id", filter=Q(feedback=1)), down=Count("id", filter=Q(feedback=-1)), total=Count("id"))

"""FT-05: the candidate's own application board (Kanban), fed by saves, Apply clicks and confirmed applications.

Rules: a click on Apply only creates an 'opened' card. 'applied' comes from the candidate ("I applied") or from an
application record that already exists (the candidate answered the follow-up, or the extension saw the ATS
confirmation). The platform sends nothing to employers.
"""
from __future__ import annotations

import logging

from django.db import transaction
from django.utils import timezone

from apps.jobs.models import ApplyClick, TrackerCard

logger = logging.getLogger(__name__)

STAGES = TrackerCard.STAGES
MAX_ATTEMPTS = 3
_RANK = {s: i for i, s in enumerate(STAGES)}


def sync_cards(user) -> None:
    """Create missing cards and move saved/opened cards forward when the evidence says so. Never moves one back."""
    from apps.employers.models import JobApplication
    from apps.users.models import SavedJob

    existing = {c.job_id: c for c in TrackerCard.objects.filter(user=user)}
    evidence: dict = {}  # job_id -> strongest stage proven by existing data

    def note(job_id, stage):
        if _RANK[stage] > _RANK.get(evidence.get(job_id), -1):
            evidence[job_id] = stage

    for job_id in SavedJob.objects.filter(user=user).values_list("job_id", flat=True):
        note(job_id, "saved")
    for job_id in ApplyClick.objects.filter(user=user).exclude(outcome="not_finished").values_list("job_id", flat=True):
        note(job_id, "opened")
    for job_id in JobApplication.objects.filter(user=user).values_list("job_id", flat=True):
        note(job_id, "applied")

    inferred = _inferred_origin(user, [j for j in evidence if j not in existing])
    now = timezone.now()
    new = []
    for j, s in evidence.items():
        if j in existing:
            continue
        source, resume = inferred.get(j, ("", None))
        new.append(TrackerCard(
            user=user, job_id=j, stage=s, source=source, resume=resume, cv_label=resume.title if resume else "",
            applied_at=now if _RANK[s] >= _RANK["applied"] and s != "closed" else None,
            responded_at=now if s in RESPONSE_STAGES else None))
    TrackerCard.objects.bulk_create(new, ignore_conflicts=True)
    for job_id, stage in evidence.items():
        card = existing.get(job_id)
        if card and card.stage in ("saved", "opened") and _RANK[stage] > _RANK[card.stage]:
            fields = {"stage": stage, "stage_changed_at": timezone.now()}
            if stage == "applied" and card.applied_at is None:
                fields["applied_at"] = timezone.now()
            TrackerCard.objects.filter(pk=card.pk).update(**fields)


def mark_applied(user, job) -> None:
    """The candidate says they applied: put their card in 'applied' (creating it) unless it is already further on."""
    now = timezone.now()
    card, _ = TrackerCard.objects.get_or_create(user=user, job=job, defaults={"stage": "applied", "applied_at": now})
    if card.stage in ("saved", "opened"):
        TrackerCard.objects.filter(pk=card.pk).update(stage="applied", stage_changed_at=now, applied_at=card.applied_at or now)


# ---- spec 14 E3: outcome learning -------------------------------------------------------------------------------

RESPONSE_STAGES = ("interview", "offer")
MIN_SAMPLE = 5  # a rate is shown only when at least this many applications are behind it


def _inferred_origin(user, job_ids) -> dict:
    """For new cards: (source, resume) the candidate's own plan or picks already say. Never guesses beyond that."""
    if not job_ids:
        return {}
    from apps.analytics.models import DailyPick, DailyPlanItem

    out: dict = {}
    for item in DailyPlanItem.objects.filter(user=user, job_id__in=job_ids).select_related("resume").order_by("day"):
        out[item.job_id] = ("daily_plan", item.resume)
    for job_id in DailyPick.objects.filter(user=user, job_id__in=job_ids).values_list("job_id", flat=True):
        out.setdefault(job_id, ("daily_picks", None))
    return out


def _rate(applied: int, responses: int):
    return round(responses / applied * 100) if applied >= MIN_SAMPLE else None


def outcomes(user) -> dict:
    """Response rate by CV and by source, from the candidate's own board only.

    applied   = cards that reached 'applied' or later (applied_at is set, or the stage proves it)
    responses = those that reached 'interview' or 'offer' (the candidate's own marks)
    rate      = responses / applied in percent, or None while fewer than MIN_SAMPLE applications are behind it.
    Nobody else's data is read. An application with no CV or no source recorded counts under "not recorded".
    """
    sync_cards(user)
    rows = list(TrackerCard.objects.filter(user=user).exclude(stage__in=("saved", "opened")))
    rows = [c for c in rows if c.stage != "closed" or c.applied_at is not None]
    by_cv: dict = {}
    by_source: dict = {}
    total_applied = total_responses = 0
    for c in rows:
        responded = c.stage in RESPONSE_STAGES or c.responded_at is not None
        total_applied += 1
        total_responses += 1 if responded else 0
        cv_key = str(c.resume_id) if c.resume_id else (f"label:{c.cv_label}" if c.cv_label else "")
        for bucket, key, label in ((by_cv, cv_key, c.cv_label or (c.resume.title if c.resume_id else "")),
                                   (by_source, c.source, c.source)):
            slot = bucket.setdefault(key, {"key": key, "label": label, "applied": 0, "responses": 0})
            slot["applied"] += 1
            slot["responses"] += 1 if responded else 0

    def finish(bucket):
        out = []
        for slot in bucket.values():
            slot["rate"] = _rate(slot["applied"], slot["responses"])
            if not slot["key"]:
                slot["label"] = ""
            out.append(slot)
        return sorted(out, key=lambda s: (-s["applied"], s["key"]))

    return {"min_sample": MIN_SAMPLE,
            "total": {"applied": total_applied, "responses": total_responses,
                      "rate": _rate(total_applied, total_responses)},
            "by_cv": finish(by_cv), "by_source": finish(by_source)}


def board(user) -> list[TrackerCard]:
    sync_cards(user)
    return list(TrackerCard.objects.filter(user=user).select_related("job", "job__company"))


def update_card(user, card_id: int, data: dict) -> TrackerCard | None:
    """Apply stage, notes and reminder_at changes. Returns None when the card is not the user's."""
    card = TrackerCard.objects.select_related("job", "job__company").filter(pk=card_id, user=user).first()
    if card is None:
        return None
    fields = []
    stage = data.get("stage")
    with transaction.atomic():
        if "source" in data:
            card.source = data["source"] or ""
            fields.append("source")
        if "resume" in data:
            from apps.resume.models import Resume

            resume = (Resume.objects.filter(user=user, uuid=data["resume"]).first() if data["resume"] else None)
            if data["resume"] and resume is None:
                return None  # another person's CV (or none): the same "not found" as a card that is not theirs
            card.resume, card.cv_label = resume, (resume.title if resume else "")
            fields += ["resume", "cv_label"]
        if stage is not None and stage != card.stage:
            card.stage = stage
            card.stage_changed_at = timezone.now()
            fields += ["stage", "stage_changed_at"]
            now = card.stage_changed_at
            if stage in ("applied", "interview", "offer") and card.applied_at is None:
                card.applied_at = now
                fields.append("applied_at")
            if stage in RESPONSE_STAGES and card.responded_at is None:
                card.responded_at = now
                fields.append("responded_at")
            # "I applied": the candidate's own confirmation, recorded once.
            # A job posted on the platform is left out inside record_application: employers read JobApplication
            # rows as real applicants, and only the on-platform apply makes one. The card still moves here.
            if stage == "applied":
                from apps.employers.quick_apply_service import quick_apply_service

                quick_apply_service.record_application(user, card.job, method="tracker_self_confirm")
        if "notes" in data:
            card.notes = data["notes"]
            fields.append("notes")
        if "reminder_at" in data:
            card.reminder_at = data["reminder_at"]
            card.reminder_sent_at = None
            card.reminder_attempts = 0
            fields += ["reminder_at", "reminder_sent_at", "reminder_attempts"]
        if fields:
            card.save(update_fields=fields + ["updated_at"])
    return card


def send_due_reminders(now=None) -> int:
    """Create one in-app notification per card whose reminder time has passed. Returns how many were sent."""
    from apps.core.flags import is_enabled
    from apps.notifications.service import create_and_deliver_notification

    if not is_enabled("applications_tracker"):
        return 0
    now = now or timezone.now()
    sent = 0
    due_ids = list(TrackerCard.objects.filter(reminder_at__lte=now, reminder_sent_at__isnull=True)
                   .order_by("reminder_at").values_list("pk", flat=True)[:500])
    for card_id in due_ids:
        # Claim the row first: of two overlapping runs, only the one whose UPDATE matches sends.
        claimed = TrackerCard.objects.filter(pk=card_id, reminder_sent_at__isnull=True,
                                             reminder_at__lte=now).update(reminder_sent_at=now)
        if not claimed:
            continue
        card = TrackerCard.objects.select_related("job", "user").get(pk=card_id)
        n = None
        try:
            n = create_and_deliver_notification(
                user=card.user,
                notification_type="application_update",
                title="Application reminder / تذكير بطلب التقديم",
                message=(f"Your reminder for {card.job.title}.\n"
                         f"تذكيرك بخصوص وظيفة {card.job.title}."),
                related_id=str(card.pk),
                related_type="tracker_card",
                related_url="/app/applications",
                priority="low",
            )
        except Exception as exc:  # one bad row must not stop the rest
            logger.warning("tracker reminder %s failed: %s", card.pk, type(exc).__name__)
        if n is not None:
            sent += 1
            continue
        # Not delivered: count the attempt. Under MAX_ATTEMPTS the claim is released for the next run; at the limit
        # the card stays marked, so a card that always fails cannot fill the 500-row window.
        attempts = card.reminder_attempts + 1
        TrackerCard.objects.filter(pk=card.pk).update(
            reminder_attempts=attempts, reminder_sent_at=now if attempts >= MAX_ATTEMPTS else None)
    return sent

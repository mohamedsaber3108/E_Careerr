"""P01 "Admin AI operator" rule: nothing AI-written is shown to the public until a staff member approves it.

An AI feature saves its text as a draft and calls `request_publish`. That makes a system request in the existing
approvals queue (apps.core.approvals, no parallel queue): a staff member with the action's permission approves or
rejects it with a reason, and each decision is audited. The approved request is the record that the draft is live;
`is_published` reads it.

Covered here: job summaries shown on the job page (`job_summary.publish`) and Arabic skill names suggested by the
translation command (`skills.translate_ar`). Win-back copy (`winback.send`) and the admin assistant's write tools
(`admin_agent.*`) were already queued; they only gain the AI label and the preview.
Switch `ai_content_approval` (on when no row exists): switching it off shows job summaries as before.
"""
from __future__ import annotations

from apps.core import approvals
from apps.core.models import ApprovalRequest

FLAG = "ai_content_approval"
SUMMARY_ACTION = "job_summary.publish"
SKILLS_ACTION = "skills.translate_ar"
MAX_SKILLS_PER_REQUEST = 200


def approval_required() -> bool:
    from apps.core.flags import is_enabled

    return is_enabled(FLAG, default=True)


# ── job summaries ────────────────────────────────────────────────────────

def request_summary_publish(summary) -> ApprovalRequest:
    title = (summary.job.title or "")[:120]
    return approvals.create_request(
        user=None, action=SUMMARY_ACTION,
        payload={"summary_id": summary.pk, "job_id": summary.job_id, "language": summary.language},
        summary=f"AI job summary ({summary.language}): {title}", ttl_hours=24 * 14)


def has_summary_request(summary_id: int) -> bool:
    """True when a request of any state exists, so a rejected or expired draft is never queued again."""
    return ApprovalRequest.objects.filter(action=SUMMARY_ACTION, payload__summary_id=summary_id).exists()


def ensure_summary_request(summary) -> bool:
    """Queue a request for a summary that was written before the approval rule existed. Lazy: called when a visitor
    asks for the page, at most once an hour per summary by the cache guard, never in bulk. True when one was created."""
    from django.core.cache import cache

    if not cache.add(f"aidraft:summary:{summary.pk}", 1, 3600):
        return False
    if has_summary_request(summary.pk):
        return False
    request_summary_publish(summary)
    return True


def is_summary_published(summary_id: int) -> bool:
    return ApprovalRequest.objects.filter(
        action=SUMMARY_ACTION, status="executed", payload__summary_id=summary_id).exists()


def _execute_summary(req: ApprovalRequest) -> dict:
    from apps.jobs.models import JobAISummary

    row = JobAISummary.objects.select_for_update().get(pk=req.payload["summary_id"])
    return {"summary_id": row.pk, "job_id": row.job_id, "published": True}


def _preview_summary(req: ApprovalRequest) -> dict:
    from apps.jobs.models import JobAISummary

    row = JobAISummary.objects.select_related("job").get(pk=req.payload["summary_id"])
    return {"kind": "text", "title": row.job.title, "language": row.language,
            "before_label": "job_description", "before": (row.job.description or "")[:1500],
            "after": row.summary, "model": row.model_id}


# ── Arabic skill names ───────────────────────────────────────────────────

def request_skill_translations(pairs: list[tuple[object, str]]) -> ApprovalRequest:
    """pairs: (skill id, suggested Arabic name). One request per batch; nothing is saved on the skills yet."""
    items = [{"skill_id": str(pk), "name_ar": name[:200]} for pk, name in pairs[:MAX_SKILLS_PER_REQUEST]]
    return approvals.create_request(
        user=None, action=SKILLS_ACTION, payload={"items": items},
        summary=f"AI Arabic names for {len(items)} skills", ttl_hours=24 * 14)


def _execute_skills(req: ApprovalRequest) -> dict:
    from apps.skills.models import Skill

    done = 0
    for item in req.payload.get("items", []):
        done += Skill.objects.filter(pk=item["skill_id"], name_ar="").update(name_ar=item["name_ar"])
    return {"updated": done}


def _preview_skills(req: ApprovalRequest) -> dict:
    from apps.skills.models import Skill

    items = req.payload.get("items", [])
    names = dict(Skill.objects.filter(pk__in=[i["skill_id"] for i in items]).values_list("pk", "name"))
    return {"kind": "pairs", "pairs": [{"before": names.get(i["skill_id"], ""), "after": i["name_ar"]} for i in items]}


approvals.register(approvals.ApprovalAction(
    key=SUMMARY_ACTION, request_permission="jobs.moderate", approve_permission="jobs.moderate",
    execute=_execute_summary, risk="low", ai_draft=True, preview=_preview_summary))
approvals.register(approvals.ApprovalAction(
    key=SKILLS_ACTION, request_permission="jobs.moderate", approve_permission="jobs.moderate",
    execute=_execute_skills, risk="low", ai_draft=True, preview=_preview_skills))

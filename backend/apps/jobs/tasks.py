"""Celery tasks of the jobs app (spec 06)."""
from __future__ import annotations

from celery import shared_task


@shared_task(ignore_result=True)
def generate_job_summary(job_id: str, language: str) -> None:
    """Build and cache the AI summary of one job in one language (skips when the gateway has no route)."""
    from apps.jobs.job_summary import generate_summary
    from apps.jobs.models import Job

    job = Job.objects.filter(pk=job_id).first()
    if job is not None:
        generate_summary(job, language)


@shared_task(ignore_result=True)
def send_apply_followup(click_id: int) -> None:
    """Two hours after an Apply click, ask "Did you finish applying?" once (skips if answered or applied)."""
    from apps.jobs.apply_tracking import send_followup

    send_followup(click_id)


@shared_task(ignore_result=True)
def send_tracker_reminders() -> int:
    """FT-05: in-app notification for every tracker card whose reminder time has passed (no-op if the switch is off)."""
    from apps.jobs.tracker import send_due_reminders

    return send_due_reminders()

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

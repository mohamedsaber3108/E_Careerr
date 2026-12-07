"""One place that decides whether a job's apply URL may be shown (direct apply release gate).

Every path that returns or sends an apply URL to a user goes through `safe_apply_url`: the URL is returned
only when the job has a verified direct link, the job is open, and the final host is not a blocked aggregator.
"""
from __future__ import annotations

from apps.verification.models import is_blocked_domain


def safe_apply_url(job) -> str | None:
    """The employer apply URL for `job`, or None. Accepts a Job or any object with the same apply fields."""
    if hasattr(job, "can_apply_direct"):
        return job.public_apply_url
    url = getattr(job, "direct_apply_url", "") or ""
    if not url or not getattr(job, "apply_url_verified", False) or is_blocked_domain(url):
        return None
    return url


def clean_indexed_apply_url(url: str | None) -> str:
    """For an apply URL read back from a search index (it can be stale): drop it when the host is blocked."""
    url = url or ""
    return "" if (not url or is_blocked_domain(url)) else url


def live_apply_urls(job_ids) -> dict[str, str]:
    """Apply URL per job id read from the database now, through the same gate as every other path.

    The search index copy can be stale (a job that failed re-verification, was demoted or expired since it was
    indexed), so search results take the URL from here. A job that is missing from the result has no Apply link.
    """
    from apps.jobs.models import Job

    ids = [str(i) for i in job_ids if i]
    if not ids:
        return {}
    try:
        jobs = Job.objects.filter(pk__in=ids)
        return {str(j.pk): (j.public_apply_url or "") for j in jobs}
    except (ValueError, TypeError):  # an id that is not a valid primary key
        return {}

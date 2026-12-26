"""Full job text for collected jobs that were saved without it.

Two ways, cheapest first: when a collector sees the job again and now brings the text (fill_missing), and one detail
request per job for platforms whose list has no text (enrich_empty_jobs). The text comes only from the employer's own
posting. A job whose text cannot be fetched stays empty; nothing is written for it.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from urllib.parse import urlsplit

from django.utils import timezone

from apps.scraper.ats.detail import DETAIL, DetailError
from apps.skills.job_skills import store as store_job_skills

from .job_facts import newly_stated
from .text import to_plain, to_safe_html

logger = logging.getLogger(__name__)
TRIED_KEY = "_text_tried_at"     # in Job.field_provenance: the next runs move on to other jobs
RETRY_AFTER = timedelta(days=7)


def _save(job, text: str) -> bool:
    text, layout = to_plain(text), to_safe_html(text)
    if not text:
        return False
    job.description, job.description_html = text, layout
    # An update, not save(): updated_at means "last seen", so leave it.
    type(job).objects.filter(pk=job.pk).update(description=text, description_html=layout)
    store_job_skills(job)
    return True


def fill_missing(job, job_data: dict) -> bool:
    """A job seen again: take the text when ours is empty, its layout, and facts that were not stated before.
    Never replaces what we have."""
    raw = job_data.get("description") or ""
    new = newly_stated(job, job_data)
    if raw and not job.description_html and to_plain(raw) == (job.description or "").strip():
        new["description_html"] = to_safe_html(raw)
    if new:
        for field, value in new.items():
            setattr(job, field, value)
        type(job).objects.filter(pk=job.pk).update(**new)
    return not (job.description or "").strip() and _save(job, job_data.get("description") or "")


def enrich_empty_jobs(limit: int = 200) -> dict:
    from apps.jobs.visibility import public_visible_jobs

    now = timezone.now()
    tried = filled = failed = 0
    jobs = public_visible_jobs().filter(description="", ats_platform__in=DETAIL).select_related("company") \
        .order_by("-posted_at", "-id")
    for job in jobs.iterator(chunk_size=200):
        if tried >= limit:
            break
        seen_at = (job.field_provenance or {}).get(TRIED_KEY)
        if seen_at and seen_at > (now - RETRY_AFTER).isoformat():
            continue
        host, read = DETAIL[job.ats_platform]
        parts = urlsplit(job.direct_apply_url or "")
        if not (parts.netloc == host or (host.startswith(".") and parts.netloc.endswith(host))):
            continue
        tried += 1
        try:
            filled += _save(job, read(parts))
        except DetailError as exc:
            failed += 1
            logger.warning("job_text_fetch_failed job=%s error=%s", job.pk, exc)
        # An update, not save(): updated_at means "last seen on the employer's site".
        type(job).objects.filter(pk=job.pk).update(field_provenance={**(job.field_provenance or {}), TRIED_KEY: now.isoformat()})
    return {"tried": tried, "filled": filled, "failed": failed}

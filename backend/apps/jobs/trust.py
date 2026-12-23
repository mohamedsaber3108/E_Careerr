"""Spec 14 E1: what a job card and a job page say about how much to trust a posting.

One function, `trust_signals(job)`, read by the list and the detail serializer behind the `job_trust_signals`
switch. It states only what the data supports:

- still_open / checked_hours_ago: the employer's apply page was checked by our verifier and the job still shows an
  Apply button. A job whose latest check failed is NOT called "still open".
- repost_count: how many times the employer posted this role again under a new id on the same ATS
  (Job.record_repost). It is a count, not a verdict.
- ghost_warning: a soft warning, never an accusation. `reposted_often` (repost_count at or above the threshold) or
  `last_check_failed` (the last re-verification could not confirm the posting on the employer's page; a timeout
  counts too, so the text says "could not confirm", not "removed").

Reads no database table: everything comes from the job row, so it adds no query to a list page.
"""
from __future__ import annotations

from django.conf import settings
from django.utils import timezone

SWITCH = "job_trust_signals"
REVERIFY_KEY = "_reverify"  # same key as apps.verification.reverify.PROVENANCE_KEY (a test pins them together)
DEFAULT_REPOST_THRESHOLD = 3

GHOST_REPOSTED = "reposted_often"
GHOST_CHECK_FAILED = "last_check_failed"


def repost_threshold() -> int:
    """Reposts from which the warning shows (setting JOB_GHOST_REPOST_THRESHOLD, default 3, never below 2)."""
    try:
        return max(int(getattr(settings, "JOB_GHOST_REPOST_THRESHOLD", DEFAULT_REPOST_THRESHOLD)), 2)
    except (TypeError, ValueError):
        return DEFAULT_REPOST_THRESHOLD


def _last_check_failed(job) -> bool:
    meta = (job.field_provenance or {}).get(REVERIFY_KEY) or {}
    try:
        return int(meta.get("consecutive_failures", 0)) >= 1
    except (TypeError, ValueError):
        return False


def trust_signals(job, now=None) -> dict:
    now = now or timezone.now()
    checked = job.apply_url_checked_at if job.has_verified_direct_apply else None
    failed = _last_check_failed(job)
    still_open = bool(checked) and not failed and bool(job.can_apply_direct)
    hours = None
    if still_open:
        hours = max(int((now - checked).total_seconds() // 3600), 0)
    reposts = int(job.repost_count or 0)
    ghost = None
    if reposts >= repost_threshold():
        ghost = GHOST_REPOSTED
    elif failed:
        ghost = GHOST_CHECK_FAILED
    return {
        "still_open": still_open,
        "checked_hours_ago": hours,
        "checked_at": checked if still_open else None,
        "repost_count": reposts,
        "ghost_warning": ghost,
    }

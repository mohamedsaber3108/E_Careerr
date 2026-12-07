"""Spec 02 task 5: scheduled re-verification of visible jobs' apply links.

Two-strike rule: the first failed check only counts; the second consecutive
failure demotes the job to quality_state "broken". A success resets the count.
The counter lives in Job.field_provenance["_reverify"] (no migration).
GET-only through the engine; nothing is ever submitted.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.db.models import F
from django.utils import timezone

from apps.jobs.models import Job

logger = logging.getLogger(__name__)

PROVENANCE_KEY = "_reverify"
STRIKE_LIMIT = 2


def _strike_limit() -> int:
    """Consecutive failed checks before a job is demoted to broken (setting VERIFICATION_REVERIFY_STRIKES, default 2)."""
    try:
        return max(int(getattr(settings, "VERIFICATION_REVERIFY_STRIKES", STRIKE_LIMIT) or STRIKE_LIMIT), 1)
    except (TypeError, ValueError):
        return STRIKE_LIMIT


def notify_admins_reverify_summary(summary: dict) -> None:
    """One aggregated admin notification per run (category apply_links), only when something
    failed. The dedupe key is per day, so repeat runs the same day raise its count."""
    logger.info("reverify_summary %s", summary)
    problems = summary.get("failed_once", 0) + summary.get("demoted", 0) + summary.get("errors", 0)
    if not problems:
        return
    from apps.core.admin_notifications import raise_notification

    body = ", ".join(f"{k}={v}" for k, v in summary.items())
    raise_notification(
        category="apply_links",
        severity="high" if summary.get("demoted") else "warning",
        title=f"Apply link re-verification: {summary.get('demoted', 0)} demoted, "
              f"{summary.get('failed_once', 0)} failed once",
        body=body,
        dedupe_key=f"reverify:summary:{timezone.localdate().isoformat()}",
        entity_ref="reverify",
    )


def select_stale_jobs(stale_hours: int, batch_size: int):
    cutoff = timezone.now() - timedelta(hours=stale_hours)
    from django.db.models import Q
    return list(
        Job.objects.visible()
        .filter(is_expired=False)
        .exclude(direct_apply_url="")
        .filter(Q(apply_url_checked_at__isnull=True) | Q(apply_url_checked_at__lt=cutoff))
        .order_by(F("apply_url_checked_at").asc(nulls_first=True), "id")[:batch_size]
    )


def _failures(job) -> int:
    meta = (job.field_provenance or {}).get(PROVENANCE_KEY) or {}
    try:
        return int(meta.get("consecutive_failures", 0))
    except (TypeError, ValueError):
        return 0


def _set_failures(job, count: int) -> None:
    prov = dict(job.field_provenance or {})
    if count:
        prov[PROVENANCE_KEY] = {
            "consecutive_failures": count,
            "last_failed_at": timezone.now().isoformat(),
        }
    else:
        prov.pop(PROVENANCE_KEY, None)
    job.field_provenance = prov


def run_reverification(engine=None) -> dict:
    from apps.scraper import politeness

    stale_hours = int(getattr(settings, "VERIFICATION_REVERIFY_STALE_HOURS", 24))
    batch_size = int(getattr(settings, "VERIFICATION_REVERIFY_BATCH_SIZE", 200))
    if engine is None:
        from apps.verification.engine import VerificationEngine
        engine = VerificationEngine()

    summary = {"checked": 0, "ok": 0, "failed_once": 0, "demoted": 0, "errors": 0}
    for job in select_stale_jobs(stale_hours, batch_size):
        prior_quality, prior_status = job.quality_state, job.status
        try:
            politeness.wait_for_url_host(job.direct_apply_url)
            result = engine.verify_job(job)
            failed = result.status != "verified"
        except Exception:  # one bad job must not stop the run
            logger.exception("reverify_error job=%s", job.pk)
            summary["errors"] += 1
            failed = True
            result = None
        summary["checked"] += 1

        if not failed:
            if _failures(job):
                _set_failures(job, 0)
                job.save(update_fields=["field_provenance"])
            summary["ok"] += 1
            continue

        strikes = _failures(job) + 1
        _set_failures(job, strikes)
        if strikes >= _strike_limit():
            job.quality_state = "broken"
            job.apply_url_verified = False
            summary["demoted"] += 1
        else:
            # The engine already rejected the job; a first strike must not hide it.
            job.quality_state, job.status = prior_quality, prior_status
            summary["failed_once"] += 1
        job.apply_url_checked_at = timezone.now()
        job.save(update_fields=[
            "field_provenance", "quality_state", "status",
            "apply_url_verified", "apply_url_checked_at",
        ])

    from apps.verification.policy import save_reverify_summary

    save_reverify_summary(summary)
    notify_admins_reverify_summary(summary)
    return summary

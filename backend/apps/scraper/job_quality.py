"""Job Quality Engine cadence: recompute job states on a schedule, not only at ingestion.

One daily run (`tasks.sweep_stale_jobs`, behind the switch `job_quality_sweep`, default OFF). Every step is capped by
`JOB_QUALITY_BATCH_SIZE` (default 500) and the whole run holds a single-instance lock. "Last seen" means
`Job.updated_at` (bumped by every re-sighting, see `Job.mark_reseen`); a step only acts on a job whose source ran
successfully after that time, so a down source never ages its jobs. Employer-posted jobs are never touched.

Ladder for a scraped, visible job that its source stops showing:
    day JOB_UNSEEN_DEMOTE_DAYS (14)  active / direct_verified  -> probably_active (still visible, Apply unchanged)
    day JOB_STALE_AFTER_DAYS   (30)  any visible state          -> stale (hidden; the prior state is kept)
    +JOB_STALE_EXPIRE_DAYS     (30)  stale                      -> expired (is_expired, reason not_seen_in_source)
A re-sighting at any point goes back via `mark_reseen` (stale returns to its prior state).

Other steps: keep the canonical of a duplicate alive while the duplicate is still seen; give a duplicate back its
own listing when its canonical is gone; re-check broken apply links (capped) and restore those that work again.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.db.models import F, Q
from django.utils import timezone

from apps.jobs.models import Job

logger = logging.getLogger(__name__)

FLAG = "job_quality_sweep"
LOCK_NAME = "job_quality_sweep"
HEALTH_NAME = "job_quality_sweep"
BROKEN_RECHECK_CAP = 50
BROKEN_RECHECK_AFTER_DAYS = 3


def _setting(name: str, default: int) -> int:
    try:
        return max(int(getattr(settings, name, default) or default), 1)
    except (TypeError, ValueError):
        return default


def _scraped_unseen(cutoff, states):
    """Scraped (not employer-posted) jobs in `states` not seen since `cutoff`, whose source ran since."""
    return Job.objects.filter(
        quality_state__in=states, is_expired=False, source__isnull=False, employer_posting__isnull=True,
        updated_at__lt=cutoff, source__last_success_at__gt=F("updated_at"))


def keep_canonicals(batch: int) -> int:
    """A canonical job stays alive while a duplicate of it is still being seen by some source."""
    since = timezone.now() - timedelta(days=_setting("JOB_UNSEEN_DEMOTE_DAYS", 14))
    ids = set()
    for prov in (Job.objects.filter(quality_state="duplicate", updated_at__gte=since)
                 .values_list("field_provenance", flat=True)[:batch]):
        target = (prov or {}).get("_duplicate_of")
        if target:
            ids.add(str(target))
    if not ids:
        return 0
    return Job.objects.filter(pk__in=[i for i in ids if i.isdigit()], is_expired=False,
                              updated_at__lt=since).update(updated_at=timezone.now())


def demote_unseen(batch: int) -> int:
    cutoff = timezone.now() - timedelta(days=_setting("JOB_UNSEEN_DEMOTE_DAYS", 14))
    ids = list(_scraped_unseen(cutoff, ("active", "direct_verified")).values_list("pk", flat=True)[:batch])
    # update() on purpose: it keeps updated_at, so the unseen clock for the next step keeps running
    return Job.objects.filter(pk__in=ids).update(quality_state="probably_active")


def mark_stale(batch: int) -> int:
    cutoff = timezone.now() - timedelta(days=_setting("JOB_STALE_AFTER_DAYS", 30))
    qs = _scraped_unseen(cutoff, Job.QUALITY_VISIBLE_STATES).order_by("updated_at")[:batch]
    return sum(1 for job in qs if job.mark_stale())  # mark_stale bumps updated_at: that is "stale since"


def expire_stale(batch: int) -> int:
    cutoff = timezone.now() - timedelta(days=_setting("JOB_STALE_EXPIRE_DAYS", 30))
    # updated_at is "stale since" here. Like every other step, only act when the source ran since then.
    ids = list(Job.objects.filter(quality_state="stale", updated_at__lt=cutoff, employer_posting__isnull=True,
                                  source__isnull=False, source__last_success_at__gt=F("updated_at"))
               .values_list("pk", flat=True)[:batch])
    return Job.objects.filter(pk__in=ids).update(
        quality_state="expired", is_expired=True, expired_reason="not_seen_in_source")


def restore_orphaned_duplicates(batch: int) -> int:
    """A duplicate whose canonical is gone or no longer visible gets its own listing back (needs_verification)."""
    restored = 0
    for job in Job.objects.filter(quality_state="duplicate", is_expired=False)[:batch]:
        target = (job.field_provenance or {}).get("_duplicate_of")
        canon = Job.objects.filter(pk=target).only("quality_state", "is_expired").first() if str(target).isdigit() else None
        if canon is not None and canon.quality_state in Job.QUALITY_VISIBLE_STATES and not canon.is_expired:
            continue
        prov = dict(job.field_provenance or {})
        prov["_was_duplicate_of"] = prov.pop("_duplicate_of", "")
        job.field_provenance, job.quality_state = prov, "needs_verification"
        job.save(update_fields=["field_provenance", "quality_state", "updated_at"])
        restored += 1
    return restored


def recheck_broken(batch: int, engine=None) -> int:
    """Re-check a capped number of broken apply links; a link that works again returns the job to the visible set."""
    from apps.scraper import politeness

    cutoff = timezone.now() - timedelta(days=BROKEN_RECHECK_AFTER_DAYS)
    qs = (Job.objects.filter(quality_state="broken", is_expired=False, employer_posting__isnull=True)
          .exclude(direct_apply_url="")
          .filter(Q(apply_url_checked_at__isnull=True) | Q(apply_url_checked_at__lt=cutoff))
          .order_by(F("apply_url_checked_at").asc(nulls_first=True))[:min(batch, BROKEN_RECHECK_CAP)])
    if engine is None:
        from apps.verification.engine import VerificationEngine
        engine = VerificationEngine()
    back = 0
    for job in qs:
        prior_status = job.status
        try:
            politeness.wait_for_url_host(job.direct_apply_url)
            result = engine.verify_job(job)
        except Exception:  # one bad job must not stop the run
            logger.exception("broken_recheck_error job=%s", job.pk)
            continue
        job.apply_url_checked_at = timezone.now()
        if result.status == "verified":
            prov = dict(job.field_provenance or {})
            prov.pop("_reverify", None)
            job.field_provenance, job.quality_state = prov, "direct_verified"
            back += 1
        else:
            job.quality_state, job.status = "broken", prior_status  # the engine may have rejected it: undo that
            job.apply_url_verified = False
        job.save(update_fields=["apply_url_checked_at", "quality_state", "status", "field_provenance",
                                "apply_url_verified"])
    return back


def run_sweep() -> dict:
    """The whole daily run. Returns counts per step; records the run in PipelineHealth."""
    from apps.core.flags import is_enabled
    from apps.core.models import PipelineHealth
    from apps.scraper.task_lock import single_instance

    if not is_enabled(FLAG, default=False):
        return {"skipped": "feature_disabled"}
    batch = _setting("JOB_QUALITY_BATCH_SIZE", 500)
    started = timezone.now()
    with single_instance(LOCK_NAME, ttl=3 * 3600) as got:
        if not got:
            return {"skipped": "locked"}
        out = {"days": _setting("JOB_STALE_AFTER_DAYS", 30), "batch": batch}
        try:
            out["kept_canonicals"] = keep_canonicals(batch)
            out["demoted"] = demote_unseen(batch)
            out["stale"] = mark_stale(batch)
            out["expired"] = expire_stale(batch)
            out["duplicates_restored"] = restore_orphaned_duplicates(batch)
            out["broken_restored"] = recheck_broken(batch)
        except Exception as exc:
            PipelineHealth.objects.update_or_create(task_name=HEALTH_NAME, defaults={
                "last_run_at": started, "last_status": "failed", "last_error": str(exc)[:500]})
            raise
        duration = (timezone.now() - started).total_seconds()
        row, created = PipelineHealth.objects.get_or_create(task_name=HEALTH_NAME, defaults={
            "last_run_at": started, "last_status": "success", "last_duration": duration, "run_count": 1})
        if not created:
            row.last_run_at, row.last_status, row.last_duration, row.last_error = started, "success", duration, ""
            row.run_count += 1
            row.save()
        return out

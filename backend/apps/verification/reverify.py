"""Spec 02 task 5: scheduled re-verification of visible jobs' apply links, built to run at scale.

Each run takes a capped batch of jobs that are due (not checked for VERIFICATION_REVERIFY_STALE_HOURS), most
important first: jobs that show an Apply button, then jobs with recent views, then the oldest-checked. It never sends
more than VERIFICATION_REVERIFY_PER_HOST_PER_RUN checks to one employer host (and the scraper politeness layer spaces
calls to a host), stops when VERIFICATION_REVERIFY_TIME_BUDGET_SECONDS is used up so a run never reaches the next
schedule, and skips itself if the previous run is still going.

Failure rule: a job is demoted to quality_state "broken" (the Apply button goes) after VERIFICATION_REVERIFY_STRIKES
consecutive failed checks (default 2, the same setting the job quality sweep uses). A check that failed on a
timeout, network error or 429/5xx is "transient" and needs at least two in a row whatever the setting says, so a
single timeout never demotes. A success resets the count. The counter lives in
Job.field_provenance["_reverify"] (no migration). GET-only through the engine; nothing is ever submitted.

Every run leaves one metric row (checked, ok, failed_once, demoted, errors, duration, why it stopped) in
ApplyLinkSetting.last_reverify_summary, with the last RUN_HISTORY rows under "history".
"""
from __future__ import annotations

import logging
import time
from datetime import timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.db.models import F
from django.utils import timezone

from apps.jobs.models import Job

logger = logging.getLogger(__name__)

PROVENANCE_KEY = "_reverify"
STRIKE_LIMIT = 2
TRANSIENT_MIN_STRIKES = 2  # a timeout or network error alone never demotes
RUN_HISTORY = 30
LOCK_KEY = "verification:reverify:running"
DEFAULT_TIME_BUDGET_SECONDS = 1500  # the task runs hourly; stay well inside the hour
DEFAULT_PER_HOST_PER_RUN = 5
DEFAULT_PER_ATS_HOST_PER_RUN = 40  # a shared ATS board holds many employers' jobs
SCAN_FACTOR = 25  # rows looked at per batch slot when hosts are capped
RECENT_VIEW_DAYS = 7
HOT_JOBS = 500  # shortcut: only the 500 most viewed jobs rank by views; the rest tie at zero. Raise if needed.


def _strike_limit() -> int:
    """Consecutive failed checks before a job is demoted to broken (setting VERIFICATION_REVERIFY_STRIKES, default 2)."""
    try:
        return max(int(getattr(settings, "VERIFICATION_REVERIFY_STRIKES", STRIKE_LIMIT) or STRIKE_LIMIT), 1)
    except (TypeError, ValueError):
        return STRIKE_LIMIT


def _int_setting(name: str, default: int, minimum: int = 1) -> int:
    try:
        return max(int(getattr(settings, name, default) or default), minimum)
    except (TypeError, ValueError):
        return default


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


def select_stale_jobs(stale_hours: int, batch_size: int, per_host: int | None = None):
    """Jobs due for a check, most important first, at most `batch_size`, at most `per_host` per employer host.

    Order: Apply button shown (verified direct link), then recent views, then the oldest check (never checked first).
    """
    from django.db.models import Case, Count, IntegerField, Q, Value, When

    from apps.events.models import EventLog
    from apps.events.types import JOB_VIEWED

    cutoff = timezone.now() - timedelta(hours=stale_hours)
    since = timezone.now() - timedelta(days=RECENT_VIEW_DAYS)
    # One grouped read of recent views (uses the event_type + created_at index), top HOT_JOBS only, instead of a
    # correlated subquery evaluated for every due job.
    hot = (EventLog.objects.filter(event_type=JOB_VIEWED, target_type="job", created_at__gte=since)
           .order_by().values("target_id").annotate(n=Count("id")).order_by("-n")[:HOT_JOBS])
    view_counts = {}
    for row in hot:
        try:
            view_counts[int(row["target_id"])] = row["n"]
        except ValueError:
            continue
    views_expr = (Case(*[When(pk=pk, then=Value(n)) for pk, n in view_counts.items()],
                       default=Value(0), output_field=IntegerField())
                  if view_counts else Value(0, output_field=IntegerField()))
    qs = (
        Job.objects.visible()
        .filter(is_expired=False)
        .exclude(direct_apply_url="")
        .filter(Q(apply_url_checked_at__isnull=True) | Q(apply_url_checked_at__lt=cutoff))
        .annotate(
            _tier=Case(When(apply_url_verified=True, then=Value(0)), default=Value(1), output_field=IntegerField()),
            _views=views_expr,
        )
        .order_by("_tier", F("_views").desc(), F("apply_url_checked_at").asc(nulls_first=True), "id")
    )
    if per_host is None:
        return list(qs[:batch_size])
    ats_per_host = max(per_host, _int_setting("VERIFICATION_REVERIFY_PER_ATS_HOST_PER_RUN", DEFAULT_PER_ATS_HOST_PER_RUN))
    picked, per = [], {}
    # Keep scanning down the queue until the batch is full, so busy hosts at the top never starve the rest.
    # shortcut: the scan stops after batch_size * SCAN_FACTOR rows; raise SCAN_FACTOR if one host holds more.
    for job in _scan(qs, batch_size * SCAN_FACTOR):
        host = (urlsplit(job.direct_apply_url).hostname or "").lower()
        cap = ats_per_host if _is_shared_ats_host(host) else per_host
        if per.get(host, 0) >= cap:
            continue
        per[host] = per.get(host, 0) + 1
        picked.append(job)
        if len(picked) >= batch_size:
            break
    return picked


def _scan(qs, limit: int):
    """Yield up to `limit` rows of the ordered queryset, fetched in chunks."""
    for n, job in enumerate(qs.iterator(chunk_size=500)):
        if n >= limit:
            return
        yield job


def _is_shared_ats_host(host: str) -> bool:
    """A job board shared by many employers (greenhouse.io, lever.co ...), not one employer's own site."""
    from apps.scraper.pipeline.employer_resolver import ATS_HOSTS

    return any(host == h or host.endswith("." + h) for h in ATS_HOSTS)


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


def _is_transient(result) -> bool:
    """A failed check that says nothing about the page: no answer at all, a timeout, 408, 425, 429 or a 5xx."""
    if result is None:  # the engine raised: network error, timeout, DNS
        return True
    if getattr(result, "ats_platform_detected", "") == "BLOCKED_AGGREGATOR":
        return False  # decided from the address alone, not from a fetch
    code = getattr(result, "http_status_code", None)
    if code is None:
        return True
    return code in (408, 425, 429) or code >= 500


def _record_run(summary: dict) -> None:
    """Save this run's metric row and keep the last RUN_HISTORY rows."""
    from apps.verification import policy

    policy.save_reverify_summary(summary, history_limit=RUN_HISTORY)


def run_reverification(engine=None, clock=time.monotonic) -> dict:
    from django.core.cache import cache

    from apps.scraper import politeness

    stale_hours = _int_setting("VERIFICATION_REVERIFY_STALE_HOURS", 24)
    batch_size = _int_setting("VERIFICATION_REVERIFY_BATCH_SIZE", 200)
    per_host = _int_setting("VERIFICATION_REVERIFY_PER_HOST_PER_RUN", DEFAULT_PER_HOST_PER_RUN)
    budget = _int_setting("VERIFICATION_REVERIFY_TIME_BUDGET_SECONDS", DEFAULT_TIME_BUDGET_SECONDS)
    strikes_needed = _strike_limit()
    if engine is None:
        from apps.verification.engine import VerificationEngine
        engine = VerificationEngine()

    # One run at a time: a run that overlaps the next schedule would double the load on every host.
    if not cache.add(LOCK_KEY, "1", timeout=budget + 600):
        return {"skipped": "already_running"}
    started_at, t0 = timezone.now(), clock()
    summary = {"started_at": started_at.isoformat(), "checked": 0, "ok": 0, "failed_once": 0, "demoted": 0,
               "errors": 0, "stopped_by": "done", "batch_size": batch_size}
    try:
        jobs = select_stale_jobs(stale_hours, batch_size, per_host)
        summary["selected"] = len(jobs)
        for job in jobs:
            if clock() - t0 >= budget:
                summary["stopped_by"] = "time_budget"
                break
            prior_quality, prior_status, prior_verified = job.quality_state, job.status, job.apply_url_verified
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
            needed = max(strikes_needed, TRANSIENT_MIN_STRIKES) if _is_transient(result) else strikes_needed
            if strikes >= needed:
                job.quality_state = "broken"
                job.apply_url_verified = False
                summary["demoted"] += 1
            else:
                # The engine already rejected the job; a failed check short of the limit must not hide it.
                job.quality_state, job.status = prior_quality, prior_status
                job.apply_url_verified = prior_verified  # the Apply button stays until the limit is reached
                summary["failed_once"] += 1
            job.apply_url_checked_at = timezone.now()
            job.save(update_fields=[
                "field_provenance", "quality_state", "status",
                "apply_url_verified", "apply_url_checked_at",
            ])
        else:
            if summary["selected"] >= batch_size:
                summary["stopped_by"] = "batch_end"
    finally:
        cache.delete(LOCK_KEY)
        summary["duration_seconds"] = round(clock() - t0, 1)

    _record_run(summary)
    notify_admins_reverify_summary(summary)
    return summary

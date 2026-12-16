"""Spec 13 R6: non-urgent AI work through a provider's batch API.

The platform stores no prompt or answer for a batch. It stores the provider batch id, the user/feature/task ids
and a callback key. A scheduled poller reads results once, records AIUsage with source="batch", hands the text
to the feature, and lets the provider copy expire. A caller whose provider has no batch API gets None and should
fall back to `gateway.generate`.
"""
from __future__ import annotations

import importlib
import json
import logging
import uuid
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone

from . import redaction, usage
from .errors import AIProviderError
from .providers import PROVIDERS
from .resolve import enabled, resolve

logger = logging.getLogger(__name__)


class TerminalBatchError(Exception):
    """A batch result that can never succeed (missing job, empty answer): do not retry."""


POLL_LOCK = "ai:batch:poll:lock"
MAX_ATTEMPTS = 6
MAX_AGE = timedelta(hours=24)
# callback key -> dotted function (response, context dict). Only these keys can be stored on a job.
BATCH_CALLBACKS = {
    "job_summary": "apps.jobs.job_summary.apply_batch_summary",
}
# fallback key -> dotted function (context dict) run once when a batch cannot produce a result.
BATCH_FALLBACKS = {
    "job_summary": "apps.jobs.job_summary.fallback_batch_summary",
}
# callback key -> context keys it may carry. Keeps prompt/PII text out of the row.
BATCH_CONTEXT_KEYS = {
    "job_summary": {"job_id", "language"},
}


def _route_for(job):
    from .resolve import _to_resolved

    if not job.route_id:
        return None
    from apps.intelligence.models import AIModelRoute

    row = (AIModelRoute.objects.select_related("credential", "fallback_route__credential")
           .filter(pk=job.route_id).first())
    return _to_resolved(row) if row else None


def _call(target: str, *args) -> None:
    module_name, func_name = target.rsplit(".", 1)
    func = getattr(importlib.import_module(module_name), func_name)
    func(*args)


def submit(request, *, task: str, feature: str, user_id: int | None = None, callback: str = "",
           context: dict | None = None):
    """Send one request as a batch. Returns the AIBatchJob, or None when no batch-capable route exists.

    The request is redacted exactly like a live call before it leaves. On any provider error the caller should
    fall back to the normal gateway path, so a batch problem never loses the work.
    """
    from apps.intelligence.models import AIBatchJob

    context = context or {}
    if callback and callback not in BATCH_CALLBACKS:
        raise ValueError(f"Unknown batch callback: {callback}")
    allowed = BATCH_CONTEXT_KEYS.get(callback, set())
    if set(context) - allowed:
        raise ValueError("Batch context has keys this callback does not allow")
    if len(json.dumps(context)) > 500 or any(not isinstance(v, (str, int)) for v in context.values()):
        raise ValueError("Batch context must be small id values")
    from . import budget, limits

    budget.check(feature)  # a hard global/feature budget stops batch work too
    if user_id and limits.hit_for(user_id) is not None:
        return None  # the caller's live path gives the person their degrade/limit answer
    route = resolve(task) if enabled() else None
    if route is None:
        return None
    provider = PROVIDERS.get(route.provider)
    if provider is None or not getattr(provider, "supports_batch", False):
        return None
    job = AIBatchJob.objects.create(provider=route.provider, route_id=route.route_id, task=task, feature=feature,
                                    user_id=user_id, callback=callback, context=context,
                                    status="submitted")
    try:
        safe = redaction.apply_request(request, route.provider)
        batch_id = provider.create_batch(route, [(str(job.pk), safe)])
    except Exception as exc:
        job.status, job.error = "error", type(exc).__name__[:300]
        job.save(update_fields=["status", "error", "updated_at"])
        logger.warning("ai_batch_submit_failed job=%s error=%s", job.pk, type(exc).__name__)
        return None
    if not batch_id or len(str(batch_id)) > 120:
        job.status, job.error = "error", "provider returned an invalid batch id"
        job.save(update_fields=["status", "error", "updated_at"])
        return None
    job.batch_id = str(batch_id)
    job.save(update_fields=["batch_id", "updated_at"])
    return job


def _finish(job, response, route, source="batch") -> bool:
    return bool(usage.record(route=route, task=job.task, feature=job.feature, user_id=job.user_id,
                             response=response, request=None, source=source))


def _callback(job, response) -> None:
    target = BATCH_CALLBACKS.get(job.callback)
    if target:
        _call(target, response, job.context)


def _fallback(job) -> None:
    target = BATCH_FALLBACKS.get(job.callback)
    if not target:
        return
    try:
        _call(target, job.context)
    except Exception:
        logger.warning("ai_batch_fallback_failed job=%s", job.pk, exc_info=True)


def _fail(job, error: str) -> None:
    """Terminal failure: no more polling, and the feature gets its live fallback once.

    When the provider already billed the batch, a live fallback would bill twice, so it is skipped.
    """
    job.status, job.error = "error", error[:300]
    job.completed_at = timezone.now()
    job.save(update_fields=["status", "error", "attempts", "usage_recorded", "completed_at", "updated_at"])
    if job.usage_recorded:
        logger.warning("ai_batch_failed_after_billing job=%s error=%s", job.pk, error[:120])
        return
    _fallback(job)


def _retry(job, error: str) -> None:
    job.attempts += 1
    if job.attempts >= MAX_ATTEMPTS:
        _fail(job, f"{error} (gave up after {job.attempts} tries)")
        return
    job.status, job.error = "callback_error", error[:300]
    job.save(update_fields=["status", "error", "attempts", "usage_recorded", "updated_at"])


def _poll_jobs() -> dict:
    from apps.intelligence.models import AIBatchJob

    done = errors = 0
    now = timezone.now()
    jobs = AIBatchJob.objects.filter(status__in=("submitted", "callback_error")).order_by("updated_at")[:20]
    for job in jobs:
        # rotate the window: a job still in progress or waiting on a provider must not block newer jobs
        AIBatchJob.objects.filter(pk=job.pk).update(updated_at=now)
        if not job.batch_id:
            # submit writes the provider id just after creating the row; give it a few minutes
            if job.created_at > now - timedelta(minutes=5):
                continue
            _fail(job, "provider returned no batch id")
            errors += 1
            continue
        if job.created_at < now - MAX_AGE:
            _fail(job, "batch did not finish within 24 hours")
            errors += 1
            continue
        route = _route_for(job)
        provider = PROVIDERS.get(job.provider)
        if route is None or provider is None:
            _fail(job, "route or provider no longer available")
            errors += 1
            continue
        try:
            status = provider.batch_status(route, job.batch_id)
            if status in ("canceled", "cancelled", "expired", "failed"):
                _fail(job, f"provider status {status}")
                errors += 1
                continue
            if status not in ("ended", "completed"):
                continue
            results = provider.batch_results(route, job.batch_id)
            found = results.get(str(job.pk))
            if found is None:
                _fail(job, "provider returned no result")
                errors += 1
                continue
            response, error = found
            if error:
                _fail(job, f"provider result {error}")
                errors += 1
                continue
            if not job.usage_recorded:
                if not _finish(job, response, route):
                    raise RuntimeError("usage record failed")
                job.usage_recorded = True
                job.save(update_fields=["usage_recorded", "updated_at"])
            _callback(job, response)
        except TerminalBatchError as exc:
            _fail(job, str(exc))
            errors += 1
            continue
        except AIProviderError as exc:
            # transport/provider trouble must not burn the retry cap; the 24h age limit ends it
            if not exc.retryable:
                _retry(job, type(exc).__name__)
            logger.warning("ai_batch_provider_failed job=%s error=%s", job.pk, type(exc).__name__)
            errors += 1
            continue
        except Exception as exc:
            _retry(job, type(exc).__name__)
            logger.warning("ai_batch_poll_failed job=%s error=%s", job.pk, type(exc).__name__)
            errors += 1
            continue
        job.status, job.error = "done", ""
        job.completed_at = timezone.now()
        job.save(update_fields=["status", "error", "attempts", "usage_recorded", "completed_at", "updated_at"])
        done += 1
    return {"done": done, "errors": errors}


def poll() -> dict:
    """Read finished batches once and run their callbacks. One poller at a time per shared cache."""
    token = uuid.uuid4().hex
    if not cache.add(POLL_LOCK, token, 1800):
        return {"done": 0, "errors": 0, "skipped": 1}
    try:
        return _poll_jobs()
    finally:
        if cache.get(POLL_LOCK) == token:
            cache.delete(POLL_LOCK)

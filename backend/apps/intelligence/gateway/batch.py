"""Spec 13 R6: non-urgent AI work through a provider's batch API.

The platform stores no prompt or answer for a batch. It stores the provider batch id, the user/feature/task ids
and a callback key. A scheduled poller reads results once, records AIUsage with source="batch", hands the text
to the feature, and lets the provider copy expire. A caller whose provider has no batch API gets None and should
fall back to `gateway.generate`.
"""
from __future__ import annotations

import importlib
import logging

from django.utils import timezone

from . import redaction, usage
from .providers import PROVIDERS
from .resolve import enabled, resolve

logger = logging.getLogger(__name__)

# callback key -> dotted function (response, context dict). Only these keys can be stored on a job.
BATCH_CALLBACKS = {
    "job_summary": "apps.jobs.job_summary.apply_batch_summary",
}


def _route_for(job):
    from .resolve import _to_resolved

    if not job.route_id:
        return None
    from apps.intelligence.models import AIModelRoute

    row = AIModelRoute.objects.select_related("credential", "fallback_route__credential").filter(pk=job.route_id).first()
    return _to_resolved(row) if row else None


def submit(request, *, task: str, feature: str, user_id: int | None = None, callback: str = "",
           context: dict | None = None):
    """Send one request as a batch. Returns the AIBatchJob, or None when no batch-capable route exists.

    The request is redacted exactly like a live call before it leaves. On any provider error the caller should
    fall back to the normal gateway path, so a batch problem never loses the work.
    """
    from apps.intelligence.models import AIBatchJob

    if callback and callback not in BATCH_CALLBACKS:
        raise ValueError(f"Unknown batch callback: {callback}")
    route = resolve(task) if enabled() else None
    if route is None:
        return None
    provider = PROVIDERS.get(route.provider)
    if provider is None or not getattr(provider, "supports_batch", False):
        return None
    job = AIBatchJob.objects.create(provider=route.provider, route_id=route.route_id, task=task, feature=feature,
                                    user_id=user_id, callback=callback, context=context or {},
                                    status="submitted")
    try:
        safe = redaction.apply_request(request, route.provider)
        batch_id = provider.create_batch(route, [(str(job.pk), safe)])
    except Exception as exc:
        job.status, job.error = "error", type(exc).__name__[:300]
        job.save(update_fields=["status", "error", "updated_at"])
        logger.warning("ai_batch_submit_failed job=%s error=%s", job.pk, type(exc).__name__)
        return None
    if not batch_id:
        job.status, job.error = "error", "provider returned no batch id"
        job.save(update_fields=["status", "error", "updated_at"])
        return None
    job.batch_id = batch_id
    job.save(update_fields=["batch_id", "updated_at"])
    return job


def _finish(job, response, source="batch") -> None:
    usage.record(route=_route_for(job), task=job.task, feature=job.feature, user_id=job.user_id,
                 response=response, request=None, source=source)


def _callback(job, response) -> None:
    target = BATCH_CALLBACKS.get(job.callback)
    if not target:
        return
    module_name, func_name = target.rsplit(".", 1)
    func = getattr(importlib.import_module(module_name), func_name)
    func(response, job.context)


def poll() -> dict:
    """Read finished batches once and run their callbacks. Safe to call often."""
    from apps.intelligence.models import AIBatchJob

    done = errors = 0
    for job in AIBatchJob.objects.filter(status__in=("submitted", "callback_error")):
        route = _route_for(job)
        provider = PROVIDERS.get(job.provider)
        if route is None or provider is None:
            job.status, job.error = "error", "route or provider no longer available"
            job.save(update_fields=["status", "error", "updated_at"])
            errors += 1
            continue
        try:
            status = provider.batch_status(route, job.batch_id)
            if status not in ("ended", "completed"):
                continue
            results = dict(provider.batch_results(route, job.batch_id))
            if str(job.pk) not in results:
                raise ValueError("no result for this request")
            response = results[str(job.pk)]
            _finish(job, response)
            _callback(job, response)
        except Exception as exc:
            job.status = "callback_error"
            job.error = type(exc).__name__[:300]
            job.save(update_fields=["status", "error", "updated_at"])
            logger.warning("ai_batch_poll_failed job=%s error=%s", job.pk, type(exc).__name__)
            errors += 1
            continue
        job.status, job.error = "done", ""
        job.completed_at = timezone.now()
        job.save(update_fields=["status", "error", "completed_at", "updated_at"])
        done += 1
    return {"done": done, "errors": errors}
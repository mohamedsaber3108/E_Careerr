"""Celery tasks for synthetic monitoring (spec 09 req 1.1)."""
import logging
import random
from urllib.parse import urlparse

from celery import shared_task
from apps.core.task_locks import single_instance
from django.conf import settings

from . import synthetic
from .models import SyntheticCheckResult

logger = logging.getLogger(__name__)


def _enabled() -> bool:
    return bool(getattr(settings, 'MONITORING_SYNTHETIC_ENABLED', False))


def _previous_passed(name: str):
    prev = SyntheticCheckResult.objects.filter(name=name).order_by('-checked_at', '-id').first()
    return None if prev is None else prev.passed


@shared_task(name='apps.monitoring.tasks.run_synthetic_checks')
@single_instance("monitoring.synthetic", ttl=600)
def run_synthetic_checks():
    """GET each own-site check, record it, notify only on state change."""
    if not _enabled():
        return {'skipped': True}
    timeout = int(getattr(settings, 'MONITORING_SYNTHETIC_TIMEOUT', 10))
    summary = {}
    for check in synthetic.get_checks():
        name, url = check['name'], check['url']
        if not synthetic.is_own_url(url):
            logger.error("Synthetic check %s skipped: %s is not an own host", name, url)
            continue
        previous = _previous_passed(name)
        status, latency, error = synthetic.probe(url, timeout)
        passed = status == check['expected_status']
        SyntheticCheckResult.objects.create(
            name=name, url=url, status_code=status, latency_ms=latency,
            passed=passed, error_message=error or '',
            detail={'expected_status': check['expected_status']},
        )
        summary[name] = passed
        if not passed:
            from . import incidents

            incidents.auto_open_from_check(name, url, status, check['expected_status'], error or '')
        elif previous is False:
            from . import incidents

            incidents.resolve_for_key(f"synthetic:{name}"[:200], 'Check passes again')
        if previous is True and not passed:
            synthetic.notify_ops(
                f"Synthetic check FAILED: {name} ({url}) got {status}, "
                f"expected {check['expected_status']}. {error}".strip())
        elif previous is False and passed:
            synthetic.notify_ops(f"Synthetic check RECOVERED: {name} ({url})")
    return summary


@shared_task(name='apps.monitoring.tasks.sweep_incidents')
@single_instance("monitoring.sweep_incidents", ttl=600)
def sweep_incidents():
    """Open an incident for every open critical admin alert. No-op while incident_center is off."""
    from . import incidents

    return {'touched': incidents.sweep_critical_alerts()}


@shared_task(name='apps.monitoring.tasks.send_security_summary')
@single_instance("monitoring.security_summary", ttl=1800)
def send_security_summary():
    """One digest of the security detection rules (spec 09 task 5). Off by default."""
    if not getattr(settings, 'MONITORING_SECURITY_SUMMARY_ENABLED', False):
        return {'skipped': True}
    from . import security_summary

    return security_summary.run_summary()


@shared_task(name='apps.monitoring.tasks.sample_direct_links')
@single_instance("monitoring.direct_links", ttl=3600)
def sample_direct_links():
    """Daily GET sample of verified direct apply URLs; alert below threshold."""
    if not _enabled():
        return {'skipped': True}
    from apps.jobs.models import Job

    n = int(getattr(settings, 'MONITORING_DIRECT_LINK_SAMPLE_SIZE', 20))
    threshold = float(getattr(settings, 'MONITORING_DIRECT_LINK_MIN_ALIVE', 0.9))
    delay = float(getattr(settings, 'MONITORING_DIRECT_LINK_HOST_DELAY', 1.0))
    timeout = int(getattr(settings, 'MONITORING_SYNTHETIC_TIMEOUT', 10))

    qs = Job.objects.visible().filter(apply_url_verified=True).exclude(direct_apply_url='')
    ids = list(qs.values_list('id', flat=True))
    picked = random.sample(ids, min(n, len(ids)))
    if not picked:
        return {'sampled': 0}

    last_seen, alive, failures = {}, 0, []
    for job in Job.objects.filter(id__in=picked):
        url = job.direct_apply_url
        synthetic.politeness_sleep(last_seen, (urlparse(url).hostname or '').lower(), delay)
        status, _latency, _err = synthetic.probe(url, timeout)
        if 0 < status < 400:
            alive += 1
        else:
            failures.append({'job_id': str(job.id), 'status': status})

    total = len(picked)
    share = alive / total
    passed = share >= threshold
    SyntheticCheckResult.objects.create(
        name='direct_link_sample', passed=passed,
        detail={'sampled': total, 'alive': alive, 'share_alive': share,
                'threshold': threshold, 'failures': failures[:20]},
    )
    if not passed:
        synthetic.notify_ops(
            f"Direct-link sample: only {alive}/{total} alive ({share:.0%}), "
            f"below threshold {threshold:.0%}")
    return {'sampled': total, 'alive': alive, 'share_alive': share}

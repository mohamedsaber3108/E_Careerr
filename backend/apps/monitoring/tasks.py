"""Celery tasks for synthetic monitoring (spec 09 req 1.1)."""
import logging
import random
from datetime import timedelta
from urllib.parse import urlparse

from celery import shared_task
from apps.core.task_locks import single_instance
from django.conf import settings

from . import synthetic
from .models import SyntheticCheckResult

logger = logging.getLogger(__name__)


def _enabled() -> bool:
    return bool(getattr(settings, 'MONITORING_SYNTHETIC_ENABLED', False))


def _failures_before_alert() -> int:
    return max(1, int(getattr(settings, 'MONITORING_FAILURES_BEFORE_ALERT', 3)))


def _failure_streak(name: str) -> int:
    """How many of the latest results of this check failed in a row."""
    streak = 0
    rows = SyntheticCheckResult.objects.filter(name=name).order_by('-checked_at', '-id').values_list('passed', flat=True)
    for passed in rows[:_failures_before_alert() + 5]:
        if passed:
            break
        streak += 1
    return streak


ERROR_RATE_KEY = 'error-rate'


def check_error_rate(now=None) -> dict:
    """Share of failed synthetic runs in the last MONITORING_ERROR_WINDOW_MINUTES (default 15). At or above
    MONITORING_ERROR_RATE_THRESHOLD (default 0.5, 0 turns it off) with at least 4 runs in the window: one admin
    alert (a repeat only raises its count). Below it again: the alert is resolved."""
    from django.utils import timezone

    threshold = float(getattr(settings, 'MONITORING_ERROR_RATE_THRESHOLD', 0.5))
    if threshold <= 0:
        return {'skipped': True}
    window = int(getattr(settings, 'MONITORING_ERROR_WINDOW_MINUTES', 15))
    now = now or timezone.now()
    rows = SyntheticCheckResult.objects.filter(checked_at__gte=now - timedelta(minutes=window)) \
        .exclude(name='direct_link_sample')
    total = rows.count()
    failed = rows.filter(passed=False).count()
    rate = (failed / total) if total else 0.0
    if total >= 4 and rate >= threshold:
        synthetic.raise_check_alert(
            ERROR_RATE_KEY, f"Error rate {rate:.0%} in the last {window} minutes ({failed} of {total} checks failed)",
            "high")
        return {'rate': rate, 'alert': True}
    synthetic.resolve_alert_key(ERROR_RATE_KEY)
    return {'rate': rate, 'alert': False}


@shared_task(name='apps.monitoring.tasks.run_synthetic_checks')
@single_instance("monitoring.synthetic", ttl=1800)  # worst case: every check times out (checks x timeout) plus the alert path
def run_synthetic_checks(force: bool = False):
    """GET each own-site check, record it, notify only on state change. `force` (the admin "Run now" action, M18.4)
    runs the checks even while MONITORING_SYNTHETIC_ENABLED is off; it still only calls the site's own hosts."""
    if not (force or _enabled()):
        return {'skipped': True}
    timeout = int(getattr(settings, 'MONITORING_SYNTHETIC_TIMEOUT', 10))
    summary = {}
    for check in synthetic.get_checks():
        name, url = check['name'], check['url']
        if not synthetic.is_own_url(url):
            logger.error("Synthetic check %s skipped: %s is not an own host", name, url)
            continue
        status, latency, error = synthetic.probe(url, timeout)
        passed = status == check['expected_status']
        SyntheticCheckResult.objects.create(
            name=name, url=url, status_code=status, latency_ms=latency,
            passed=passed, error_message=error or '',
            detail={'expected_status': check['expected_status']},
        )
        summary[name] = passed
        from . import incidents

        if passed:
            # Recovery clears this check's alert and incident (one open alert per check).
            if synthetic.clear_alert(name, url):
                logger.info("Synthetic check %s recovered", name)
            incidents.resolve_for_key(f"synthetic:{name}"[:200], 'Check passes again')
        elif _failure_streak(name) >= _failures_before_alert():
            # Only a run of failures raises the alert and opens the incident; a repeat of the same state
            # raises the same deduped alert (its count goes up, no new row).
            synthetic.notify_ops(
                f"Synthetic check FAILED: {name} ({url}) got {status}, "
                f"expected {check['expected_status']}. {error}".strip())
            # One incident per check: while it is open the failing runs add no further timeline lines.
            if not incidents.is_open(f"synthetic:{name}"):
                incidents.auto_open_from_check(name, url, status, check['expected_status'], error or '')
    check_error_rate()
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


@shared_task(name='apps.monitoring.tasks.beat_heartbeat')
def beat_heartbeat():
    """Written by the scheduler every minute. If beat stops, the key stops moving and the age grows."""
    from . import heartbeat

    heartbeat.beat()
    return {'ok': True}


@shared_task(name='apps.monitoring.tasks.check_system_resources')
@single_instance("monitoring.system_resources", ttl=300)
def check_system_resources():
    """CPU, memory and disk against their thresholds; raises or resolves the staff alerts (M19.1)."""
    from . import system_resources

    return {r['key']: r['value'] for r in system_resources.evaluate(raise_alerts=True)}

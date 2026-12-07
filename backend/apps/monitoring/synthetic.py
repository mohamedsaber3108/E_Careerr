"""Synthetic monitoring helpers: own-site checks and direct-link sampling.

Synthetic checks only ever call the site's own host (FRONTEND_URL host or an
ALLOWED_HOSTS entry). The direct-link sample calls employer URLs with GET
only, through safe_fetch (SSRF-guarded), with per-host politeness.
"""
import hashlib
import logging
import time
from urllib.parse import urlparse

from django.conf import settings

logger = logging.getLogger(__name__)

DEFAULT_CHECK_PATHS = ['/health/', '/api/v1/jobs/?page_size=1', '/']


def notify_ops(summary: str) -> None:
    """Ops notification hook: logs and raises one deduped admin alert (category
    "health"). Callers only call it on a state change, so this does not spam."""
    from apps.core.admin_notifications import raise_notification

    # The first words name the check and its state; the same state of the same check dedupes.
    row = raise_notification(
        category="health", severity="high" if "FAILED" in summary or "only" in summary else "info",
        title=summary[:200], body=summary,
        dedupe_key=("synthetic:direct_link_sample" if summary.startswith("Direct-link sample")
                    else "synthetic:" + hashlib.sha1(summary.split(" got ")[0].encode(), usedforsecurity=False).hexdigest()[:24]),
        entity_ref="synthetic",
    )
    _announce(row, summary)


def _announce(row, text: str) -> None:
    """Notify once, when the alert enters its state (a new row, count 1). While it stays in that state the
    deduped row only counts up; the repeats are logged at debug level."""
    if row is None or row.count <= 1:
        logger.warning("OPS NOTIFY: %s", text)
    else:
        logger.debug("OPS NOTIFY (repeat %s): %s", row.count, text)


def check_alert_key(name: str, url: str) -> str:
    """The dedupe key of the FAILED alert of one check (same rule notify_ops applies to the summary text)."""
    return "synthetic:" + hashlib.sha1(f"Synthetic check FAILED: {name} ({url})".encode()).hexdigest()[:24]


def resolve_alert_key(dedupe_key: str) -> int:
    """Resolve the open alert with this key. Returns how many rows were closed."""
    from django.utils import timezone

    from apps.core.models import AdminNotification

    return AdminNotification.objects.filter(dedupe_key=dedupe_key).exclude(status="resolved").update(
        status="resolved", resolved_at=timezone.now())


def clear_alert(name: str, url: str) -> int:
    return resolve_alert_key(check_alert_key(name, url))


def raise_check_alert(dedupe_key: str, text: str, severity: str = "high") -> None:
    from apps.core.admin_notifications import raise_notification

    row = raise_notification(category="health", severity=severity, title=text[:200], body=text,
                             dedupe_key=dedupe_key, entity_ref="synthetic")
    _announce(row, text)


def own_hosts() -> set:
    hosts = {h.lstrip('.').lower() for h in settings.ALLOWED_HOSTS if h and h != '*'}
    front = urlparse(getattr(settings, 'FRONTEND_URL', '') or '').hostname
    if front:
        hosts.add(front.lower())
    return hosts


def get_checks() -> list:
    """Configured checks as [{'name','url','expected_status'}]."""
    configured = getattr(settings, 'MONITORING_SYNTHETIC_CHECKS', None)
    base = (getattr(settings, 'FRONTEND_URL', '') or '').rstrip('/')
    checks = []
    if configured:
        items = configured
    else:
        items = [{'path': p} for p in DEFAULT_CHECK_PATHS]
    for item in items:
        url = item.get('url') or (base + item['path'])
        checks.append({
            'name': item.get('name') or item.get('path') or url,
            'url': url,
            'expected_status': int(item.get('expected_status', 200)),
        })
    return checks


def is_own_url(url: str) -> bool:
    host = (urlparse(url).hostname or '').lower()
    return bool(host) and host in own_hosts()


def probe(url: str, timeout: int):
    """GET url via safe_fetch. Returns (status_code, latency_ms, error)."""
    from apps.core.safe_fetch import safe_fetch

    allow_http = urlparse(url).scheme == 'http'
    start = time.monotonic()
    try:
        res = safe_fetch(url, method='GET', timeout=timeout, allow_http=allow_http)
        status, error = res.status_code, res.error
    except Exception as exc:  # SSRF block or unexpected failure
        status, error = 0, str(exc)[:300]
    return status, round((time.monotonic() - start) * 1000, 1), error


def politeness_sleep(last_seen: dict, host: str, delay: float) -> None:
    prev = last_seen.get(host)
    if prev is not None and delay > 0:
        wait = delay - (time.monotonic() - prev)
        if wait > 0:
            time.sleep(wait)
    last_seen[host] = time.monotonic()

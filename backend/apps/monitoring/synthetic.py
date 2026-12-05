"""Synthetic monitoring helpers: own-site checks and direct-link sampling.

Synthetic checks only ever call the site's own host (FRONTEND_URL host or an
ALLOWED_HOSTS entry). The direct-link sample calls employer URLs with GET
only, through safe_fetch (SSRF-guarded), with per-host politeness.
"""
import logging
import time
from urllib.parse import urlparse

from django.conf import settings

logger = logging.getLogger(__name__)

DEFAULT_CHECK_PATHS = ['/health/', '/api/v1/jobs/?page_size=1', '/']


def notify_ops(summary: str) -> None:
    """Ops notification hook. Logs only; no admin notification model exists
    on this branch. Extend here (email/Slack/admin notification) later."""
    logger.warning("OPS NOTIFY: %s", summary)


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

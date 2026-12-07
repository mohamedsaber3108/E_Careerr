"""Celery beat heartbeat (AUDIT 12.13).

The `beat_heartbeat` task, scheduled every minute, stores the current time in the shared cache (Redis in
production). Anything can then ask how old the last beat is:

    from apps.monitoring.heartbeat import beat_status
    beat_status()  ->  {"status": "ok" | "stale" | "unknown", "age_seconds": int | None}

"stale" means older than MONITORING_BEAT_STALE_SECONDS (default 300). "unknown" means no beat was ever stored
(a fresh start or a cache that was emptied), which `/health/ready/` should treat as not ready only after the
service has been up for longer than the limit. Read by the system-health panel and, where the readiness
endpoint exists, by its `beat` check.
"""
from __future__ import annotations

import time

from django.conf import settings
from django.core.cache import cache

KEY = "monitoring:beat_heartbeat:v1"


def beat(now: float | None = None) -> None:
    cache.set(KEY, float(now if now is not None else time.time()), 24 * 3600)


def age_seconds(now: float | None = None) -> int | None:
    stamp = cache.get(KEY)
    if stamp is None:
        return None
    return max(0, int((now if now is not None else time.time()) - float(stamp)))


def beat_status(now: float | None = None) -> dict:
    limit = int(getattr(settings, "MONITORING_BEAT_STALE_SECONDS", 300))
    age = age_seconds(now)
    if age is None:
        return {"status": "unknown", "age_seconds": None, "limit_seconds": limit}
    return {"status": "stale" if age > limit else "ok", "age_seconds": age, "limit_seconds": limit}

"""Readiness probe (AUDIT 13): GET /health/ready/.

`/health/` stays a cheap liveness check. This one reports whether the dependencies answer: database, cache and the
Celery broker, plus the Celery beat heartbeat. The public body has only a status word per dependency. Staff with the `system.health` admin permission also get the
check latency and the exception CLASS name of a failure, never a message, host name, URL or secret.

HTTP 503 when the database is down (the app cannot serve). A down cache or broker, or a stale beat, gives 200 with status "degraded",
so a Redis blip does not take the web tier out of a load balancer.
"""
from __future__ import annotations

import logging
import time

from django.core.cache import cache
from django.db import connection
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

logger = logging.getLogger(__name__)

BROKER_TIMEOUT_SECONDS = 2


def check_database() -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")


def check_cache() -> None:
    cache.set("readiness_probe", "ok", 10)
    if cache.get("readiness_probe") != "ok":
        raise RuntimeError("cache read-back failed")


def check_broker() -> None:
    from config.celery import app

    with app.connection_for_write() as conn:
        conn.ensure_connection(max_retries=1, timeout=BROKER_TIMEOUT_SECONDS)


class StaleBeat(Exception):
    """The Celery beat heartbeat is older than MONITORING_BEAT_STALE_SECONDS."""


def check_beat() -> None:
    # shortcut: a beat never seen ("unknown", fresh start or emptied cache) counts as ok, so a deploy is not flagged
    # before the first minute tick. Tighten when the service start time is available.
    from apps.monitoring.heartbeat import beat_status

    if beat_status()["status"] == "stale":
        raise StaleBeat("beat heartbeat is stale")


# The beat check is not critical: a stale beat shows as "degraded" and never turns the probe into a 503.
CHECKS = (("database", check_database), ("cache", check_cache), ("celery_broker", check_broker), ("beat", check_beat))


def _is_staff(request, view) -> bool:
    """Staff with the system-health permission (MFA gate included) see latency and error class names."""
    try:
        from apps.core import rbac

        return bool(rbac.HasAdminPermission("system.health")().has_permission(request, view))
    except Exception:
        return False


def run_checks() -> dict[str, dict]:
    results: dict[str, dict] = {}
    for name, fn in CHECKS:
        started = time.monotonic()
        try:
            fn()
            results[name] = {"status": "ok", "_ms": round((time.monotonic() - started) * 1000, 1)}
        except Exception as exc:
            logger.error("readiness_check_failed", extra={"dependency": name, "error_class": type(exc).__name__})
            results[name] = {"status": "error", "_ms": round((time.monotonic() - started) * 1000, 1),
                             "_error_class": type(exc).__name__}
    return results


class ReadinessView(APIView):
    permission_classes = [AllowAny]
    throttle_classes: list = []

    def get(self, request):
        results = run_checks()
        staff = _is_staff(request, self)
        checks = {}
        for name, r in results.items():
            item = {"status": r["status"]}
            if staff:
                item["latency_ms"] = r["_ms"]
                if "_error_class" in r:
                    item["error_class"] = r["_error_class"]
            checks[name] = item
        db_ok = results["database"]["status"] == "ok"
        all_ok = all(r["status"] == "ok" for r in results.values())
        overall = "ready" if all_ok else ("degraded" if db_ok else "unavailable")
        body = {
            "success": db_ok,
            "data": {"status": overall, "checks": checks},
            "message": f"Service is {overall}",
            "errors": None if db_ok else ["unavailable"],
        }
        resp = Response(body, status=status.HTTP_200_OK if db_ok else status.HTTP_503_SERVICE_UNAVAILABLE)
        resp["Cache-Control"] = "no-store"
        return resp

"""Extra system-health checks (spec 09 req 1.2): TLS certificate expiry and backup freshness.

Both return rows shaped like the live checks: {"name", "status", "message"} with status
healthy | warning | error | not_configured. No secret is read or returned.

TLS: only the site's own hosts (synthetic.own_hosts) over port 443, or the hosts in
settings.MONITORING_TLS_HOSTS that are also own hosts. Warn under MONITORING_TLS_WARN_DAYS
(default 21), error under MONITORING_TLS_ERROR_DAYS (default 7).

Backups: the backup job touches a marker file; we read only its modification time from
settings.MONITORING_BACKUP_MARKER_PATH. Warn when older than MONITORING_BACKUP_MAX_AGE_HOURS
(default 30), error at twice that.
"""
from __future__ import annotations

import os
import socket
import ssl
from datetime import datetime, timezone as dt_timezone

from django.conf import settings
from django.utils import timezone

from . import synthetic

TLS_TIMEOUT = 5


def _days_until(not_after: str, now: datetime | None = None) -> float:
    expires = datetime.fromtimestamp(ssl.cert_time_to_seconds(not_after), tz=dt_timezone.utc)
    return ((now or timezone.now()) - expires).total_seconds() / -86400.0


def fetch_cert_not_after(host: str, port: int = 443) -> str:
    ctx = ssl.create_default_context()
    with socket.create_connection((host, port), timeout=TLS_TIMEOUT) as sock:
        with ctx.wrap_socket(sock, server_hostname=host) as tls:
            return tls.getpeercert()["notAfter"]


def tls_hosts() -> list:
    configured = list(getattr(settings, "MONITORING_TLS_HOSTS", None) or [])
    own = synthetic.own_hosts()
    if configured:
        return sorted({h.lower() for h in configured if h.lower() in own})
    from urllib.parse import urlparse

    front = urlparse(getattr(settings, "FRONTEND_URL", "") or "")
    return [front.hostname.lower()] if front.scheme == "https" and front.hostname else []


def check_tls() -> list:
    hosts = tls_hosts()
    if not hosts:
        return [{"name": "TLS certificate", "status": "not_configured",
                 "message": "No https host to check (set FRONTEND_URL or MONITORING_TLS_HOSTS)."}]
    warn = float(getattr(settings, "MONITORING_TLS_WARN_DAYS", 21))
    err = float(getattr(settings, "MONITORING_TLS_ERROR_DAYS", 7))
    rows = []
    for host in hosts:
        name = f"TLS certificate {host}"
        try:
            days = _days_until(fetch_cert_not_after(host))
        except Exception as exc:  # unreachable host, bad chain, expired: all need a look
            rows.append({"name": name, "status": "error", "message": f"Could not read certificate: {type(exc).__name__}"})
            continue
        status = "error" if days < err else "warning" if days < warn else "healthy"
        rows.append({"name": name, "status": status, "message": f"Expires in {int(days)} days"})
    return rows


def check_backup(now: datetime | None = None) -> dict:
    path = getattr(settings, "MONITORING_BACKUP_MARKER_PATH", "") or ""
    if not path:
        return {"name": "Backup freshness", "status": "not_configured",
                "message": "MONITORING_BACKUP_MARKER_PATH is not set."}
    try:
        modified = datetime.fromtimestamp(os.stat(path).st_mtime, tz=dt_timezone.utc)
    except OSError:
        return {"name": "Backup freshness", "status": "error", "message": "Backup marker file not found."}
    limit = float(getattr(settings, "MONITORING_BACKUP_MAX_AGE_HOURS", 30))
    age = ((now or timezone.now()) - modified).total_seconds() / 3600.0
    status = "error" if age > 2 * limit else "warning" if age > limit else "healthy"
    return {"name": "Backup freshness", "status": status, "message": f"Last backup {age:.1f} h ago (limit {limit:g} h)"}


def check_restore_drill(today=None) -> dict:
    """Age of the last recorded restore drill. Warn over MONITORING_DRILL_MAX_DAYS (default 95), error at twice
    that or when the last drill failed. No drill recorded: not configured (not red)."""
    from .models import RestoreDrill

    last = RestoreDrill.objects.order_by("-performed_on", "-id").first()
    if last is None:
        return {"name": "Restore drill", "status": "not_configured", "message": "No restore drill recorded yet."}
    limit = int(getattr(settings, "MONITORING_DRILL_MAX_DAYS", 95))
    age = ((today or timezone.localdate()) - last.performed_on).days
    status = "error" if (last.result == "failed" or age > 2 * limit) else "warning" if (
        age > limit or last.result == "partial") else "healthy"
    return {"name": "Restore drill", "status": status,
            "message": f"Last drill {age} days ago ({last.get_result_display().lower()}, {last.duration_minutes} min)"}


def check_beat(now=None) -> dict:
    from . import heartbeat

    r = heartbeat.beat_status(now)
    if r["status"] == "unknown":
        return {"name": "Celery beat", "status": "warning", "message": "No scheduler heartbeat seen yet."}
    if r["status"] == "stale":
        return {"name": "Celery beat", "status": "error",
                "message": f"Scheduler or worker silent for {r['age_seconds']} s (limit {r['limit_seconds']} s). "
                           "The beat message goes through a worker, so either one may be down."}
    return {"name": "Celery beat", "status": "healthy", "message": f"Last beat {r['age_seconds']} s ago"}


def all_checks() -> list:
    try:
        return check_tls() + [check_backup(), check_restore_drill(), check_beat()]
    except Exception as exc:
        return [{"name": "TLS and backup checks", "status": "error", "message": str(exc)[:200]}]

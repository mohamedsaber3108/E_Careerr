"""CPU, memory and disk of the server the app runs on (M19.1), with thresholds that raise staff alerts.

Uses psutil when it is installed, otherwise /proc (Linux) and shutil.disk_usage. A value that cannot be read is
reported as None ("not available"), never as a made-up number.

Thresholds (percent, settings override): MONITORING_CPU_ALERT_PERCENT (90), MONITORING_MEMORY_ALERT_PERCENT (90),
MONITORING_DISK_ALERT_PERCENT (85). At or above the threshold the alert is "high"; at or above
MONITORING_RESOURCE_CRITICAL_PERCENT (95) it is "critical". Back under the threshold the alert is resolved.
"""
from __future__ import annotations

import logging
import shutil
import time

from django.conf import settings

logger = logging.getLogger(__name__)

try:  # optional
    import psutil  # type: ignore
except Exception:  # pragma: no cover - depends on the environment
    psutil = None

CPU_SAMPLE_SECONDS = 0.2
METRICS = (("cpu", "CPU"), ("memory", "Memory"), ("disk", "Disk"))
DEFAULT_THRESHOLDS = {"cpu": 90.0, "memory": 90.0, "disk": 85.0}


def _setting(name: str, default: float) -> float:
    try:
        return float(getattr(settings, name, default))
    except (TypeError, ValueError):
        return default


def thresholds() -> dict:
    return {
        "cpu": _setting("MONITORING_CPU_ALERT_PERCENT", DEFAULT_THRESHOLDS["cpu"]),
        "memory": _setting("MONITORING_MEMORY_ALERT_PERCENT", DEFAULT_THRESHOLDS["memory"]),
        "disk": _setting("MONITORING_DISK_ALERT_PERCENT", DEFAULT_THRESHOLDS["disk"]),
        "critical": _setting("MONITORING_RESOURCE_CRITICAL_PERCENT", 95.0),
    }


def _proc_cpu_times():
    with open("/proc/stat") as fh:
        parts = fh.readline().split()[1:]
    nums = [int(x) for x in parts]
    idle = nums[3] + (nums[4] if len(nums) > 4 else 0)
    return idle, sum(nums)


def cpu_percent() -> float | None:
    try:
        if psutil is not None:
            return float(psutil.cpu_percent(interval=CPU_SAMPLE_SECONDS))
        idle1, total1 = _proc_cpu_times()
        time.sleep(CPU_SAMPLE_SECONDS)
        idle2, total2 = _proc_cpu_times()
        total = total2 - total1
        return round(100.0 * (1 - (idle2 - idle1) / total), 1) if total > 0 else None
    except Exception:
        logger.warning("cpu_percent_unavailable", exc_info=True)
        return None


def memory_percent() -> float | None:
    try:
        if psutil is not None:
            return float(psutil.virtual_memory().percent)
        info = {}
        with open("/proc/meminfo") as fh:
            for line in fh:
                key, _, rest = line.partition(":")
                info[key] = int(rest.split()[0])
        total = info["MemTotal"]
        available = info.get("MemAvailable", info.get("MemFree", 0))
        return round(100.0 * (total - available) / total, 1) if total else None
    except Exception:
        logger.warning("memory_percent_unavailable", exc_info=True)
        return None


def disk_percent(path: str = "/") -> float | None:
    try:
        usage = shutil.disk_usage(path)
        return round(100.0 * usage.used / usage.total, 1) if usage.total else None
    except Exception:
        logger.warning("disk_percent_unavailable", exc_info=True)
        return None


def snapshot() -> dict:
    return {"cpu": cpu_percent(), "memory": memory_percent(), "disk": disk_percent()}


def _severity(value: float, limit: float, critical: float) -> str | None:
    if value >= critical:
        return "critical"
    return "high" if value >= limit else None


def evaluate(raise_alerts: bool = True, values: dict | None = None) -> list[dict]:
    """One row per metric: {key, label, value, limit, status ok|alert|unknown, severity}. Raises or resolves the alert."""
    from apps.core.admin_notifications import raise_notification

    from . import synthetic

    limits = thresholds()
    values = snapshot() if values is None else values
    rows = []
    for key, label in METRICS:
        value, limit = values.get(key), limits[key]
        row = {"key": key, "label": label, "value": value, "limit": limit, "status": "unknown", "severity": None}
        if value is not None:
            sev = _severity(value, limit, limits["critical"])
            row["severity"], row["status"] = sev, "alert" if sev else "ok"
            dedupe = f"resource:{key}"
            if raise_alerts:
                if sev:
                    raise_notification(category="health", severity=sev, title=f"{label} use is {value:.0f}%",
                                       body=f"{label} use is {value:.1f}% (alert threshold {limit:.0f}%).",
                                       dedupe_key=dedupe, entity_ref="resource")
                else:
                    synthetic.resolve_alert_key(dedupe)
        rows.append(row)
    return rows

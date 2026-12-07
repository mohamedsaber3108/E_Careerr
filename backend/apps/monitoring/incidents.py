"""Incident center service (spec 09). Everything is behind the `incident_center` switch (OFF).

    open_incident(...)        open or update the open incident with the same dedupe key
    auto_open_from_summary()  called by the synthetic check task on a failure
    sweep_critical_alerts()   open an incident for each open critical admin alert
    acknowledge / resolve / add_note / save_review   staff actions (the view audits them)
"""
from __future__ import annotations

import logging

from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import Incident, IncidentEntry

logger = logging.getLogger(__name__)
FLAG = "incident_center"
SEVERITIES = [s for s, _ in Incident.SEVERITY_CHOICES]


class IncidentError(ValueError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def enabled() -> bool:
    from apps.core.flags import is_enabled

    return is_enabled(FLAG, default=False)


def _entry(incident, kind, text, author=None):
    return IncidentEntry.objects.create(incident=incident, kind=kind, text=text[:2000], author=author)


def open_incident(*, title, severity, source, dedupe_key="", detail="", author=None):
    """Open an incident, or add a timeline line to the open one with this key.

    Returns None while the switch is off. Never raises: it is called from alert paths."""
    try:
        if not enabled() or severity not in SEVERITIES:
            return None
        with transaction.atomic():
            if dedupe_key:
                row = Incident.objects.select_for_update().exclude(status="resolved").filter(
                    dedupe_key=dedupe_key).first()
                if row is not None:
                    if SEVERITIES.index(severity) > SEVERITIES.index(row.severity):
                        row.severity = severity
                        row.save(update_fields=["severity"])
                    _entry(row, "auto", detail or title)
                    return row
            row = Incident.objects.create(title=title[:200], severity=severity, source=source,
                                          dedupe_key=dedupe_key[:200])
            _entry(row, "opened", detail or title, author)
            return row
    except IntegrityError:  # another worker opened it first
        return Incident.objects.exclude(status="resolved").filter(dedupe_key=dedupe_key).first()
    except Exception:
        logger.exception("incident_open_failed key=%s", dedupe_key)
        return None


def is_open(dedupe_key: str) -> bool:
    return Incident.objects.exclude(status="resolved").filter(dedupe_key=dedupe_key[:200]).exists()


def resolve_for_key(dedupe_key: str, text: str):
    """The cause went away by itself (a check passes again): close the matching open incident."""
    try:
        row = Incident.objects.exclude(status="resolved").filter(dedupe_key=dedupe_key).first()
        if row is not None:
            _set_status(row, "resolved", None, text)
    except Exception:
        logger.exception("incident_auto_resolve_failed key=%s", dedupe_key)


def _set_status(incident, status, user, text=""):
    now = timezone.now()
    incident.status = status
    if status == "acknowledged":
        incident.acknowledged_at, incident.acknowledged_by = now, user
    elif status == "resolved":
        incident.resolved_at, incident.resolved_by = now, user
    incident.save()
    _entry(incident, "status", text or f"Status: {status}", user)


def acknowledge(incident, user):
    if incident.status != "open":
        raise IncidentError("not_open")
    _set_status(incident, "acknowledged", user)


def resolve(incident, user, note=""):
    if incident.status == "resolved":
        raise IncidentError("already_resolved")
    _set_status(incident, "resolved", user, note or "Resolved")


def add_note(incident, user, text):
    text = (text or "").strip()
    if not text:
        raise IncidentError("text_required")
    return _entry(incident, "note", text, user)


def save_review(incident, user, *, summary, root_cause, follow_ups):
    if incident.status != "resolved":
        raise IncidentError("not_resolved")
    if not (summary or "").strip():
        raise IncidentError("summary_required")
    incident.review_summary = summary.strip()[:4000]
    incident.review_root_cause = (root_cause or "").strip()[:4000]
    incident.review_follow_ups = (follow_ups or "").strip()[:4000]
    incident.reviewed_at, incident.reviewed_by = timezone.now(), user
    incident.save()
    _entry(incident, "review", "Post-incident review saved", user)


def auto_open_from_check(name: str, url: str, status: int, expected: int, error: str = ""):
    return open_incident(
        title=f"Synthetic check failed: {name}", severity="high", source="synthetic",
        dedupe_key=f"synthetic:{name}"[:200],
        detail=f"{url} answered {status}, expected {expected}. {error}".strip())


def sweep_critical_alerts() -> int:
    """Open one incident per open critical admin alert. Returns how many were touched."""
    if not enabled():
        return 0
    from apps.core.models import AdminNotification

    n = 0
    for alert in AdminNotification.objects.filter(severity="critical").exclude(status="resolved")[:100]:
        if open_incident(title=alert.title, severity="critical", source="alert",
                         dedupe_key=f"alert:{alert.dedupe_key}"[:200], detail=alert.body[:1000] or alert.title):
            n += 1
    # An incident opened from an alert closes itself when that alert is no longer open and critical.
    # Incident keys are cut to 200 characters when stored, so the live keys are built and cut the same way;
    # comparing a long alert key with its cut copy would close and reopen the incident on every sweep.
    live = {f"alert:{k}"[:200] for k in AdminNotification.objects.filter(severity="critical")
            .exclude(status="resolved").values_list("dedupe_key", flat=True)}
    for inc in Incident.objects.filter(source="alert").exclude(status="resolved"):
        if inc.dedupe_key.startswith("alert:") and inc.dedupe_key not in live:
            resolve_for_key(inc.dedupe_key, "The alert was resolved")
    return n

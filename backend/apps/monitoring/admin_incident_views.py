"""Incident center admin API (mounted in apps/core/admin_urls.py). Needs system.health and the
`incident_center` switch (OFF by default). Every change writes an audit row.

GET  /admin-api/incidents/?status=open|acknowledged|resolved
POST /admin-api/incidents/                      {title, severity, note?}
GET  /admin-api/incidents/<id>/                 incident with its timeline
POST /admin-api/incidents/<id>/action/          {action: acknowledge|resolve|note|review, ...}
"""
from __future__ import annotations

from rest_framework import status
from rest_framework.views import APIView

from apps.core import rbac
from apps.core.audit import record
from apps.core.flags import FeatureEnabled
from apps.core.role_views import _body, _fail, _ok

from . import incidents
from .models import Incident


def perms():
    return [rbac.HasAdminPermission("system.health"), FeatureEnabled(incidents.FLAG, default=False)]


def _who(u):
    return u.email if u else ""


def _row(i: Incident, with_entries=False) -> dict:
    row = {
        "id": i.pk, "title": i.title, "severity": i.severity, "status": i.status, "source": i.source,
        "opened_at": i.opened_at.isoformat(),
        "acknowledged_at": i.acknowledged_at.isoformat() if i.acknowledged_at else None,
        "acknowledged_by": _who(i.acknowledged_by),
        "resolved_at": i.resolved_at.isoformat() if i.resolved_at else None,
        "resolved_by": _who(i.resolved_by),
        "review": {
            "summary": i.review_summary, "root_cause": i.review_root_cause, "follow_ups": i.review_follow_ups,
            "reviewed_at": i.reviewed_at.isoformat() if i.reviewed_at else None, "reviewed_by": _who(i.reviewed_by),
        },
    }
    if with_entries:
        row["entries"] = [
            {"id": e.pk, "kind": e.kind, "text": e.text, "author": _who(e.author),
             "created_at": e.created_at.isoformat()}
            for e in i.entries.select_related("author")
        ]
    return row


class IncidentListCreateView(APIView):
    permission_classes = perms()

    def get(self, request):
        qs = Incident.objects.all()
        wanted = request.query_params.get("status")
        if wanted in ("open", "acknowledged", "resolved"):
            qs = qs.filter(status=wanted)
        return _ok({"incidents": [_row(i) for i in qs.select_related("acknowledged_by", "resolved_by",
                                                                     "reviewed_by")[:200]]})

    def post(self, request):
        body = _body(request)
        title = str(body.get("title") or "").strip()[:200]
        severity = body.get("severity")
        if not title:
            return _fail("A title is required.", "title_required", status.HTTP_400_BAD_REQUEST, "title")
        if severity not in incidents.SEVERITIES:
            return _fail("Unknown severity.", "bad_severity", status.HTTP_400_BAD_REQUEST, "severity")
        row = Incident.objects.create(title=title, severity=severity, source="manual")
        incidents._entry(row, "opened", str(body.get("note") or title), request.user)
        record(request=request, action="incident.open", target=f"incident:{row.pk}")
        return _ok(_row(row, True), status.HTTP_201_CREATED)


class IncidentDetailView(APIView):
    permission_classes = perms()

    def get(self, request, incident_id):
        row = Incident.objects.filter(pk=incident_id).first()
        if row is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        return _ok(_row(row, True))


class IncidentActionView(APIView):
    permission_classes = perms()

    def post(self, request, incident_id):
        row = Incident.objects.filter(pk=incident_id).first()
        if row is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        body = _body(request)
        action = body.get("action")
        try:
            if action == "acknowledge":
                incidents.acknowledge(row, request.user)
            elif action == "resolve":
                incidents.resolve(row, request.user, str(body.get("note") or ""))
            elif action == "note":
                incidents.add_note(row, request.user, str(body.get("text") or ""))
            elif action == "review":
                incidents.save_review(row, request.user, summary=str(body.get("summary") or ""),
                                      root_cause=str(body.get("root_cause") or ""),
                                      follow_ups=str(body.get("follow_ups") or ""))
            else:
                return _fail("Unknown action.", "bad_action", status.HTTP_400_BAD_REQUEST, "action")
        except incidents.IncidentError as exc:
            return _fail("This action is not possible now.", exc.code, status.HTTP_409_CONFLICT)
        record(request=request, action=f"incident.{action}", target=f"incident:{row.pk}")
        row.refresh_from_db()
        return _ok(_row(row, True))

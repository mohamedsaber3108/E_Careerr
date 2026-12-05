"""
Spec 08 task 4 admin API (analytics console). Mounted in admin_urls.py.

GET /admin-api/analytics/dashboards/<name>/?days=30   reports.view   candidate|company|scraping|revenue
GET /admin-api/analytics/dictionary/                  reports.view   metric definitions (en and ar)

All routes need the `analytics_console` switch, which is OFF until staff turn it on.
"""
from __future__ import annotations

from rest_framework import status
from rest_framework.views import APIView

from apps.analytics import dashboards, dictionary
from apps.core import rbac
from apps.core.flags import FeatureEnabled
from apps.core.role_views import _fail, _ok

FLAG = "analytics_console"


def perms(code: str = "reports.view"):
    return [rbac.HasAdminPermission(code), FeatureEnabled(FLAG, default=False)]


class DashboardView(APIView):
    permission_classes = perms()

    def get(self, request, name):
        if name not in dictionary.DASHBOARDS:
            return _fail("Unknown dashboard.", "bad_dashboard", status.HTTP_404_NOT_FOUND)
        days = dashboards.clamp_days(request.query_params.get("days"))
        data = dashboards.build(name, days)
        return _ok({**data, "top_events": dashboards.top_events(days) if name == "candidate" else []})


class DictionaryView(APIView):
    permission_classes = perms()

    def get(self, request):
        return _ok({"metrics": dictionary.as_rows(), "dashboards": list(dictionary.DASHBOARDS)})


# ── segments (task 4) ─────────────────────────────────────────────────────

from django.db import IntegrityError, transaction  # noqa: E402

from apps.analytics import reports, segments  # noqa: E402
from apps.analytics.models import SavedReport, Segment  # noqa: E402
from apps.core.audit import record  # noqa: E402
from apps.core.role_views import _body  # noqa: E402


def _seg_row(s: Segment, with_count=False) -> dict:
    row = {"id": s.pk, "name": s.name, "description": s.description, "definition": s.definition,
           "updated_at": s.updated_at.isoformat()}
    if with_count:
        try:
            row.update(segments.preview(s.definition, cache_key=f"{s.pk}:{int(s.updated_at.timestamp())}"))
        except segments.SegmentError:
            row.update({"count": None, "counted_at": None})
    return row


def _segment_error(exc: segments.SegmentError):
    return _fail("The segment definition is not valid.", exc.code, status.HTTP_400_BAD_REQUEST, exc.field or None)


class SegmentListCreateView(APIView):
    permission_classes = perms()

    def get(self, request):
        rows = [_seg_row(s, with_count=True) for s in Segment.objects.all()[:200]]
        return _ok({"segments": rows, "fields": segments.catalogue()})

    def post(self, request):
        body = _body(request)
        name = str(body.get("name") or "").strip()[:120]
        if not name:
            return _fail("A name is required.", "name_required", status.HTTP_400_BAD_REQUEST, "name")
        try:
            segments.compile_definition(body.get("definition"))
        except segments.SegmentError as exc:
            return _segment_error(exc)
        try:
            with transaction.atomic():
                seg = Segment.objects.create(name=name, description=str(body.get("description") or "")[:300],
                                             definition=body["definition"], created_by=request.user)
        except IntegrityError:
            return _fail("A segment with this name exists.", "name_taken", status.HTTP_409_CONFLICT, "name")
        record(request=request, action="analytics.segment.create", target=f"segment:{seg.pk}")
        return _ok(_seg_row(seg, with_count=True), status.HTTP_201_CREATED)


class SegmentPreviewView(APIView):
    """POST {definition} -> count and freshness without saving."""

    permission_classes = perms()

    def post(self, request):
        try:
            return _ok(segments.preview(_body(request).get("definition")))
        except segments.SegmentError as exc:
            return _segment_error(exc)


class SegmentDetailView(APIView):
    permission_classes = perms()

    def put(self, request, segment_id):
        seg = Segment.objects.filter(pk=segment_id).first()
        if seg is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        body = _body(request)
        if "definition" in body:
            try:
                segments.compile_definition(body["definition"])
            except segments.SegmentError as exc:
                return _segment_error(exc)
            seg.definition = body["definition"]
        if "name" in body and str(body["name"]).strip():
            seg.name = str(body["name"]).strip()[:120]
        if "description" in body:
            seg.description = str(body["description"])[:300]
        try:
            with transaction.atomic():
                seg.save()
        except IntegrityError:
            return _fail("A segment with this name exists.", "name_taken", status.HTTP_409_CONFLICT, "name")
        record(request=request, action="analytics.segment.update", target=f"segment:{seg.pk}")
        return _ok(_seg_row(seg, with_count=True))

    def delete(self, request, segment_id):
        seg = Segment.objects.filter(pk=segment_id).first()
        if seg is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        seg.delete()
        record(request=request, action="analytics.segment.delete", target=f"segment:{segment_id}")
        return _ok({"deleted": True})


# ── reports (task 4) ──────────────────────────────────────────────────────

def _report_row(r: SavedReport) -> dict:
    return {"id": r.pk, "name": r.name, "dashboards": r.dashboards, "days": r.days, "segment_id": r.segment_id,
            "schedule": r.schedule, "recipients": r.recipients, "enabled": r.enabled,
            "last_sent_at": r.last_sent_at.isoformat() if r.last_sent_at else None, "last_status": r.last_status}


def _clean_report(body, partial=False):
    """Return (fields, error_response)."""
    out = {}
    if "name" in body or not partial:
        name = str(body.get("name") or "").strip()[:120]
        if not name:
            return None, _fail("A name is required.", "name_required", status.HTTP_400_BAD_REQUEST, "name")
        out["name"] = name
    if "dashboards" in body or not partial:
        dash = body.get("dashboards")
        if not isinstance(dash, list) or not dash or any(d not in dictionary.DASHBOARDS for d in dash):
            return None, _fail("Pick at least one known dashboard.", "bad_dashboards", status.HTTP_400_BAD_REQUEST, "dashboards")
        out["dashboards"] = list(dict.fromkeys(dash))
    if "days" in body:
        out["days"] = dashboards.clamp_days(body["days"])
    if "schedule" in body:
        if body["schedule"] not in ("none", "weekly", "monthly"):
            return None, _fail("Unknown schedule.", "bad_schedule", status.HTTP_400_BAD_REQUEST, "schedule")
        out["schedule"] = body["schedule"]
    if "enabled" in body:
        out["enabled"] = bool(body["enabled"])
    if "segment_id" in body:
        sid = body["segment_id"]
        if sid is not None and not Segment.objects.filter(pk=sid).exists():
            return None, _fail("Unknown segment.", "bad_segment", status.HTTP_400_BAD_REQUEST, "segment_id")
        out["segment_id"] = sid
    if "recipients" in body:
        ids = body["recipients"]
        if not isinstance(ids, list) or len(ids) > reports.MAX_RECIPIENTS or any(
                isinstance(i, bool) or not isinstance(i, int) for i in ids):
            return None, _fail("Recipients must be a short list of user ids.", "bad_recipients",
                               status.HTTP_400_BAD_REQUEST, "recipients")
        from django.contrib.auth import get_user_model

        for u in get_user_model().objects.filter(pk__in=ids):
            if not rbac.has_admin_permission(u, "reports.view"):
                return None, _fail("A recipient cannot read reports.", "recipient_not_allowed",
                                   status.HTTP_400_BAD_REQUEST, "recipients")
        out["recipients"] = ids
    return out, None


class ReportListCreateView(APIView):
    permission_classes = perms()

    def get(self, request):
        return _ok({"reports": [_report_row(r) for r in SavedReport.objects.all()[:200]]})

    def post(self, request):
        fields, err = _clean_report(_body(request))
        if err:
            return err
        try:
            with transaction.atomic():
                r = SavedReport.objects.create(created_by=request.user, **fields)
        except IntegrityError:
            return _fail("A report with this name exists.", "name_taken", status.HTTP_409_CONFLICT, "name")
        record(request=request, action="analytics.report.create", target=f"report:{r.pk}")
        return _ok(_report_row(r), status.HTTP_201_CREATED)


class ReportDetailView(APIView):
    permission_classes = perms()

    def put(self, request, report_id):
        r = SavedReport.objects.filter(pk=report_id).first()
        if r is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        fields, err = _clean_report(_body(request), partial=True)
        if err:
            return err
        for k, v in fields.items():
            setattr(r, k, v)
        try:
            with transaction.atomic():
                r.save()
        except IntegrityError:
            return _fail("A report with this name exists.", "name_taken", status.HTTP_409_CONFLICT, "name")
        record(request=request, action="analytics.report.update", target=f"report:{r.pk}")
        return _ok(_report_row(r))

    def delete(self, request, report_id):
        n, _ = SavedReport.objects.filter(pk=report_id).delete()
        if not n:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        record(request=request, action="analytics.report.delete", target=f"report:{report_id}")
        return _ok({"deleted": True})


class ReportRunView(APIView):
    """GET -> the report as CSV text (preview); POST -> deliver now to eligible recipients."""

    permission_classes = perms()

    def get(self, request, report_id):
        r = SavedReport.objects.filter(pk=report_id).first()
        if r is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        return _ok({"csv": reports.render_csv(r)})

    def post(self, request, report_id):
        r = SavedReport.objects.filter(pk=report_id).first()
        if r is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        sent = reports.deliver(r)
        record(request=request, action="analytics.report.send", target=f"report:{r.pk}", after={"sent": sent})
        return _ok({"sent": sent, "status": r.last_status})

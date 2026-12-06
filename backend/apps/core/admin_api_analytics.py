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
            "schedule": r.schedule, "formats": r.formats, "recipients": r.recipients, "enabled": r.enabled,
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
    if "formats" in body:
        if body["formats"] not in ("csv", "xlsx", "both"):
            return None, _fail("Unknown format.", "bad_formats", status.HTTP_400_BAD_REQUEST, "formats")
        out["formats"] = body["formats"]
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


# ── win-back (task 5) ─────────────────────────────────────────────────────
# Needs the `winback` switch (OFF by default) on top of the analytics routes' permissions.
# Reading needs reports.view. Writing needs notifications.manage, the same permission that gates broadcasts.

from apps.analytics import winback  # noqa: E402
from apps.analytics.models import WinbackDraft  # noqa: E402
from apps.core import approvals  # noqa: E402
from apps.core.audit import AuditWriteFailed  # noqa: E402
from apps.core.models import ApprovalRequest  # noqa: E402
from apps.core.role_views import _audit_down  # noqa: E402

WINBACK_FLAG = "winback"


def _wb_perms(code: str):
    return [rbac.HasAdminPermission(code), FeatureEnabled(WINBACK_FLAG, default=False)]


def _approval(draft: WinbackDraft):
    return ApprovalRequest.objects.filter(pk=draft.approval_id).first() if draft.approval_id else None


def _draft_row(d: WinbackDraft, with_results=False) -> dict:
    appr = _approval(d)
    row = {"id": d.pk, "kind": d.kind, "state": winback.state_of(d, appr), "editable": winback.editable(d, appr),
           "subject_en": d.subject_en, "body_en": d.body_en, "subject_ar": d.subject_ar, "body_ar": d.body_ar,
           "approval_id": d.approval_id, "audience_size": d.audience_size, "holdout_share": d.holdout_share,
           "ai_model": d.ai_model, "created_at": d.created_at.isoformat(),
           "approved_at": d.approved_at.isoformat() if d.approved_at else None}
    if with_results:
        row["results"] = winback.results(d)
    return row


def _wb_error(exc: winback.WinbackError):
    http = status.HTTP_503_SERVICE_UNAVAILABLE if exc.code == "ai_unavailable" else status.HTTP_400_BAD_REQUEST
    msg = {"ai_unavailable": "The AI service is not available right now. Nothing was drafted.",
           "offer_not_allowed": "Win-back messages are reminders and help only. Remove any discount, price or offer.",
           "link_not_allowed": "Do not put links or addresses in the text. The platform adds them."}.get(
        exc.code, "The message could not be saved.")
    return _fail(msg, exc.code, http, exc.detail or None)


class WinbackOverviewView(APIView):
    permission_classes = _wb_perms("reports.view")

    def get(self, request):
        counts = winback.overview_counts()
        return _ok({"settings": winback.settings_view(), "kinds": winback.KINDS, **counts,
                    "drafts": [_draft_row(d, with_results=d.approved_at is not None) for d in WinbackDraft.objects.all()[:30]]})


class WinbackDraftCreateView(APIView):
    permission_classes = _wb_perms("notifications.manage")

    def post(self, request):
        kind = str(_body(request).get("kind") or "")
        try:
            draft = winback.generate_draft(kind, request.user)
        except winback.WinbackError as exc:
            return _wb_error(exc)
        record(request=request, action="analytics.winback.draft", target=f"winback:{draft.pk} {kind}")
        return _ok(_draft_row(draft), status.HTTP_201_CREATED)


class WinbackDraftDetailView(APIView):
    def get_permissions(self):
        return [p() for p in _wb_perms("reports.view" if self.request.method == "GET" else "notifications.manage")]

    def get(self, request, draft_id):
        d = WinbackDraft.objects.filter(pk=draft_id).first()
        if d is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        return _ok(_draft_row(d, with_results=True))

    def put(self, request, draft_id):
        with transaction.atomic():
            d = WinbackDraft.objects.select_for_update().filter(pk=draft_id).first()
            if d is None:
                return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
            if not winback.editable(d, _approval(d)):
                return _fail("Only a draft can be edited.", "not_editable", status.HTTP_409_CONFLICT)
            body = _body(request)
            try:
                fields = winback.clean_text({k: body.get(k, getattr(d, k)) for k in
                                             ("subject_en", "body_en", "subject_ar", "body_ar")})
            except winback.WinbackError as exc:
                return _wb_error(exc)
            for k, v in fields.items():
                setattr(d, k, v)
            d.status, d.approval_id = "draft", None
            d.save()
        record(request=request, action="analytics.winback.edit", target=f"winback:{d.pk}")
        return _ok(_draft_row(d))


class WinbackDraftSubmitView(APIView):
    """Send the draft to the approvals queue. A second staff member decides there."""

    permission_classes = _wb_perms("notifications.manage")

    def post(self, request, draft_id):
        try:
            with transaction.atomic():
                d = WinbackDraft.objects.select_for_update().filter(pk=draft_id).first()
                if d is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                if not winback.editable(d, _approval(d)):
                    return _fail("This draft was already submitted.", "not_editable", status.HTTP_409_CONFLICT)
                size = len(winback.audience(d.kind))
                if size == 0:
                    return _fail("Nobody can be messaged in this group right now.", "empty_audience",
                                 status.HTTP_409_CONFLICT)
                req = approvals.create_request(
                    user=request.user, action=winback.ACTION, payload={"draft_id": d.pk}, request=request,
                    summary=f"Win-back reminder ({d.kind}): about {size} users, {int(winback.holdout_share() * 100)}% held out")
                d.status, d.approval_id = "pending", req.pk
                d.save(update_fields=["status", "approval_id"])
        except AuditWriteFailed:
            return _audit_down()
        except approvals.ApprovalError as exc:
            return _fail(str(exc), exc.code, status.HTTP_403_FORBIDDEN)
        return _ok(_draft_row(d), status.HTTP_201_CREATED)

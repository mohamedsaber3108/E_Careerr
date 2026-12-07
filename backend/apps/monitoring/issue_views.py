"""Issue center API. Switch `issue_center` (OFF by default); every change writes an audit row.

Admin (system.health), mounted in apps/core/admin_urls.py:
  GET/POST  /admin-api/issues/?status=&source=&severity=
  GET/PATCH /admin-api/issues/<id>/
  GET       /admin-api/test-runs/                     run history, latest failures, flaky tests
Signed-in user (monitoring/urls.py):
  POST      /monitoring/report-problem/  {page_url, text}   5 per hour per user, stores only the user id,
            the page path (no query string) and the text.
"""
from __future__ import annotations

from urllib.parse import urlparse

from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import rbac
from apps.core.audit import record
from apps.core.flags import FeatureEnabled
from apps.core.role_views import _body, _fail, _ok

from . import test_history
from .models import Incident, Issue, TestRun

FLAG = "issue_center"
REPORTS_PER_HOUR = 5
MAX_TEXT = 1000


def perms():
    return [rbac.HasAdminPermission("system.health"), FeatureEnabled(FLAG, default=False)]


def _row(i: Issue) -> dict:
    return {
        "id": i.pk, "title": i.title, "severity": i.severity, "source": i.source, "status": i.status,
        "incident_id": i.incident_id, "assignee_id": i.assignee_id,
        "assignee": i.assignee.email if i.assignee_id else "",
        "notes_en": i.notes_en, "notes_ar": i.notes_ar,
        "reporter_id": i.reporter_id, "page_url": i.page_url, "report_text": i.report_text,
        "created_at": i.created_at.isoformat(), "updated_at": i.updated_at.isoformat(),
    }


def _choice(value, choices):
    return value in {c for c, _ in choices}


class IssueListCreateView(APIView):
    permission_classes = perms()

    def get(self, request):
        qs = Issue.objects.select_related("assignee")
        for key, choices in (("status", Issue.STATUS_CHOICES), ("source", Issue.SOURCE_CHOICES),
                             ("severity", Issue.SEVERITY_CHOICES)):
            v = request.query_params.get(key)
            if v and _choice(v, choices):
                qs = qs.filter(**{key: v})
        return _ok({"issues": [_row(i) for i in qs[:200]]})

    def post(self, request):
        body = _body(request)
        title = str(body.get("title") or "").strip()[:200]
        if not title:
            return _fail("A title is required.", "title_required", status.HTTP_400_BAD_REQUEST, "title")
        sev = body.get("severity", "warning")
        if not _choice(sev, Issue.SEVERITY_CHOICES):
            return _fail("Unknown severity.", "bad_severity", status.HTTP_400_BAD_REQUEST, "severity")
        issue = Issue.objects.create(title=title, severity=sev, source="admin",
                                     notes_en=str(body.get("notes_en") or "")[:4000],
                                     notes_ar=str(body.get("notes_ar") or "")[:4000])
        record(request=request, action="issue.create", target=f"issue:{issue.pk}")
        return _ok(_row(issue), status.HTTP_201_CREATED)


class IssueDetailView(APIView):
    permission_classes = perms()

    def get(self, request, issue_id):
        i = Issue.objects.select_related("assignee").filter(pk=issue_id).first()
        if i is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        return _ok(_row(i))

    def patch(self, request, issue_id):
        i = Issue.objects.select_related("assignee").filter(pk=issue_id).first()
        if i is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        body = _body(request)
        for key, choices in (("status", Issue.STATUS_CHOICES), ("severity", Issue.SEVERITY_CHOICES)):
            if key in body:
                if not _choice(body[key], choices):
                    return _fail("Unknown value.", f"bad_{key}", status.HTTP_400_BAD_REQUEST, key)
                setattr(i, key, body[key])
        if "title" in body:
            title = str(body["title"] or "").strip()[:200]
            if not title:
                return _fail("A title is required.", "title_required", status.HTTP_400_BAD_REQUEST, "title")
            i.title = title
        for key in ("notes_en", "notes_ar"):
            if key in body:
                setattr(i, key, str(body[key] or "")[:4000])
        if "assignee_id" in body:
            aid = body["assignee_id"]
            if aid is None:
                i.assignee = None
            else:
                user = get_user_model().objects.filter(pk=aid, is_active=True).first() \
                    if isinstance(aid, int) and not isinstance(aid, bool) else None
                if user is None or not rbac.has_admin_permission(user, "system.health"):
                    return _fail("The assignee must be staff who can see system health.", "bad_assignee",
                                 status.HTTP_400_BAD_REQUEST, "assignee_id")
                i.assignee = user
        if "incident_id" in body:
            iid = body["incident_id"]
            if iid is not None and (isinstance(iid, bool) or not isinstance(iid, int)
                                    or not Incident.objects.filter(pk=iid).exists()):
                return _fail("Unknown incident.", "bad_incident", status.HTTP_400_BAD_REQUEST, "incident_id")
            i.incident_id = iid
        i.save()
        record(request=request, action="issue.update", target=f"issue:{i.pk}",
               after={k: body[k] for k in ("status", "severity", "assignee_id", "incident_id") if k in body})
        return _ok(_row(i))


class TestRunHistoryView(APIView):
    permission_classes = perms()

    def get(self, request):
        runs = list(TestRun.objects.all()[:30])
        latest = runs[0] if runs else None
        return _ok({
            "runs": [{"id": r.pk, "sha": r.sha, "label": r.label, "passed": r.passed, "failed": r.failed,
                      "skipped": r.skipped, "duration_seconds": r.duration_seconds,
                      "imported_at": r.imported_at.isoformat()} for r in runs],
            "latest_failures": [{"test_id": f.test_id, "kind": f.kind, "message": f.message}
                                for f in (latest.failures.all()[:50] if latest else [])],
            "flaky": test_history.flaky_summary(),
        })


def _page_path(value) -> str:
    try:
        return urlparse(str(value or "")).path[:500]
    except ValueError:
        return ""


class ReportProblemView(APIView):
    permission_classes = [IsAuthenticated, FeatureEnabled(FLAG, default=False)]

    def post(self, request):
        body = _body(request)
        text = str(body.get("text") or "").strip()
        if not text:
            return _fail("Tell us what went wrong.", "text_required", status.HTTP_400_BAD_REQUEST, "text")
        if len(text) > MAX_TEXT:
            return _fail("The text is too long.", "text_too_long", status.HTTP_400_BAD_REQUEST, "text")
        key = f"issue_report:{request.user.pk}"
        cache.add(key, 0, 3600)
        try:
            count = cache.incr(key)
        except ValueError:
            cache.set(key, 1, 3600)
            count = 1
        if count > REPORTS_PER_HOUR:
            return _fail("Too many reports. Try again later.", "rate_limited", status.HTTP_429_TOO_MANY_REQUESTS)
        path = _page_path(body.get("page_url"))
        Issue.objects.create(title=f"User report on {path or 'unknown page'}"[:200], severity="warning",
                             source="user-report", reporter=request.user, page_url=path, report_text=text)
        return Response({"success": True, "data": {"received": True}}, status=status.HTTP_201_CREATED)

"""P01: redirect manager API under /admin-api/redirects/ and the public lookup /core/redirects/.

Admin side needs `content.publish` plus the switch `redirects_manager` (default OFF). Every write writes its audit
row with record_strict in the same transaction. The public lookup returns only active rows and nothing when the
switch is off.
"""
from __future__ import annotations

from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from apps.core import rbac
from apps.core import redirects as rd
from apps.core.audit import record_strict
from apps.core.flags import FeatureEnabled, is_enabled
from apps.core.models import Redirect
from apps.core.role_views import _audit_down, _AuditWriteFailed, _body, _fail, _ok

GATE = FeatureEnabled(rd.FLAG, default=False)
MANAGE = rbac.HasAdminPermission("content.publish")


def redirect_row(r: Redirect) -> dict:
    return {"uuid": str(r.uuid), "source": r.source, "target": r.target, "status_code": r.status_code,
            "is_active": r.is_active, "note": r.note, "updated_at": r.updated_at,
            "created_by": r.created_by.email if r.created_by_id else ""}


def _err(exc: rd.RedirectError):
    return _fail(exc.message, exc.code, status.HTTP_400_BAD_REQUEST, exc.field)


class RedirectListCreateView(APIView):
    permission_classes = [GATE, MANAGE]

    def get(self, request):
        return _ok({"results": [redirect_row(r) for r in Redirect.objects.select_related("created_by")[:500]]})

    def post(self, request):
        body = _body(request)
        try:
            source = rd.clean_source(body.get("source"))
            target = rd.clean_target(body.get("target"))
            code = rd.clean_status(body.get("status_code"))
            active = bool(body.get("is_active", True))
            rd.check_no_loop(source, target)
            with transaction.atomic():
                r = Redirect.objects.create(source=source, target=target, status_code=code, is_active=active,
                                            note=str(body.get("note") or "")[:300], created_by=request.user)
                record_strict(request=request, action="redirect.create", target=f"redirect:{r.uuid}",
                              status_code=201, after={"source": source, "target": target, "status": code,
                                                      "active": active})
        except rd.RedirectError as exc:
            return _err(exc)
        except IntegrityError:
            return _fail("A redirect from this path already exists.", "duplicate", status.HTTP_409_CONFLICT, "source")
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(redirect_row(r), status.HTTP_201_CREATED)


class RedirectDetailView(APIView):
    permission_classes = [GATE, MANAGE]

    def patch(self, request, redirect_uuid):
        body = _body(request)
        try:
            with transaction.atomic():
                r = Redirect.objects.select_for_update().filter(uuid=redirect_uuid).first()
                if r is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                before = {"source": r.source, "target": r.target, "status": r.status_code, "active": r.is_active}
                if "source" in body:
                    r.source = rd.clean_source(body.get("source"))
                if "target" in body:
                    r.target = rd.clean_target(body.get("target"))
                if "status_code" in body:
                    r.status_code = rd.clean_status(body.get("status_code"))
                if "is_active" in body:
                    r.is_active = bool(body.get("is_active"))
                if "note" in body:
                    r.note = str(body.get("note") or "")[:300]
                if r.is_active:
                    rd.check_no_loop(r.source, r.target, exclude_id=r.pk)
                r.save()
                record_strict(request=request, action="redirect.update", target=f"redirect:{r.uuid}",
                              status_code=200, before=before,
                              after={"source": r.source, "target": r.target, "status": r.status_code,
                                     "active": r.is_active})
        except rd.RedirectError as exc:
            return _err(exc)
        except IntegrityError:
            return _fail("A redirect from this path already exists.", "duplicate", status.HTTP_409_CONFLICT, "source")
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(redirect_row(r))

    def delete(self, request, redirect_uuid):
        try:
            with transaction.atomic():
                r = Redirect.objects.select_for_update().filter(uuid=redirect_uuid).first()
                if r is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                before = {"source": r.source, "target": r.target, "status": r.status_code, "active": r.is_active}
                r.delete()
                record_strict(request=request, action="redirect.delete", target=f"redirect:{redirect_uuid}",
                              status_code=200, before=before)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"deleted": True})


class PublicRedirectsView(APIView):
    """Active redirects for the site to apply. Empty when the switch is off."""

    permission_classes = [AllowAny]
    authentication_classes: list = []

    def get(self, request):
        if not is_enabled(rd.FLAG, default=False):
            return _ok({"redirects": []})
        rows = Redirect.objects.filter(is_active=True)
        path = request.query_params.get("path")
        if path is not None:  # lookup for one visited path; trailing slash and query are ignored
            wanted = (path.split("?", 1)[0].split("#", 1)[0].rstrip("/") or "/")[:200]
            rows = rows.filter(source=wanted)
        return _ok({"redirects": list(rows.values("source", "target", "status_code")[:1000])})

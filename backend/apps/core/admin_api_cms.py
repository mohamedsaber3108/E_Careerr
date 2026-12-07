"""
Spec 04 task 5: CMS admin API and the public read endpoint.

Mounted under /admin-api/cms/ (see admin_urls.py) and /core/cms/blocks/ (public). Behind the switch
`cms_console` (default OFF; when off the public endpoint returns no blocks and the site shows its built-in text).

Permissions: `content.review` edits drafts and approves; `content.publish` publishes or rolls back and also
needs a step-up code. Every write writes its audit row with record_strict in the same transaction.
AI-created drafts (ai_generated) cannot be published until a person approves them.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from django.db import IntegrityError, transaction
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from apps.accounts.mfa import RequiresStepUp
from apps.core import cms, rbac
from apps.core.audit import record_strict
from apps.core.flags import FeatureEnabled, is_enabled
from apps.core.models_cms import CmsBlock, CmsVersion
from apps.core.role_views import _audit_down, _AuditWriteFailed, _body, _fail, _ok

GATE = FeatureEnabled(cms.FLAG, default=False)
REVIEW = rbac.HasAdminPermission("content.review")
PUBLISH = rbac.HasAdminPermission("content.publish")
PAGE_SIZE = 50


def version_row(v: CmsVersion, full: bool = False) -> dict:
    row = {
        "number": v.number, "status": v.status, "ai_generated": v.ai_generated, "note": v.note,
        "created_at": v.created_at, "created_by": v.created_by.email if v.created_by_id else "",
        "approved_by": v.approved_by.email if v.approved_by_id else "", "approved_at": v.approved_at,
        "published_by": v.published_by.email if v.published_by_id else "", "published_at": v.published_at,
        "publish_at": v.publish_at,
    }
    if full:
        row.update(content_en=v.content_en, content_ar=v.content_ar)
    return row


def block_row(b: CmsBlock, with_versions: bool = False) -> dict:
    live = cms.live_version(b)
    latest = b.versions.first()
    row = {
        "uuid": str(b.uuid), "page": b.page, "key": b.key, "title": b.title,
        "live_version": live.number if live else None, "latest_version": latest.number if latest else None,
        "latest_status": latest.status if latest else None, "updated_at": b.updated_at,
    }
    if with_versions:
        row["versions"] = [version_row(v, full=True) for v in b.versions.select_related(
            "created_by", "approved_by", "published_by")]
    return row


def _block(block_uuid):
    return CmsBlock.objects.filter(uuid=block_uuid).first()


def _cms_fail(exc: cms.CmsError):
    return _fail(exc.message, exc.code, status.HTTP_400_BAD_REQUEST, exc.field)


def _schedule(body):
    """Optional ISO datetime in the future. Returns (value, error response)."""
    raw = body.get("publish_at")
    if not raw:
        return None, None
    from django.utils import timezone

    when = parse_datetime(str(raw))
    if when is None or timezone.is_naive(when):
        return None, _fail("Use an ISO date and time with a time zone.", "validation_error",
                           status.HTTP_400_BAD_REQUEST, "publish_at")
    return when, None


class BlockListCreateView(APIView):
    permission_classes = [GATE, REVIEW]

    def get(self, request):
        qs = CmsBlock.objects.all()
        if request.query_params.get("page"):
            qs = qs.filter(page=request.query_params["page"])
        try:
            page = max(int(request.query_params.get("page_number", 1)), 1)
        except ValueError:
            page = 1
        total = qs.count()
        rows = qs[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]
        return _ok({"count": total, "page": page, "page_size": PAGE_SIZE, "results": [block_row(b) for b in rows]})

    def post(self, request):
        body = _body(request)
        try:
            page = cms.validate_slug(body.get("page"), "page")
            key = cms.validate_slug(body.get("key"), "key")
            with transaction.atomic():
                block = CmsBlock.objects.create(page=page, key=key, title=str(body.get("title") or "")[:200],
                                                created_by=request.user)
                v = cms.add_version(block, user=request.user, content_en=body.get("content_en"),
                                    content_ar=body.get("content_ar"), note=str(body.get("note") or ""))
                record_strict(request=request, action="cms.block_create", target=f"cms:{page}/{key}",
                              status_code=201, after={"version": v.number})
        except cms.CmsError as exc:
            return _cms_fail(exc)
        except IntegrityError:
            return _fail("A block with this page and key already exists.", "duplicate", status.HTTP_409_CONFLICT)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(block_row(block, with_versions=True), status.HTTP_201_CREATED)


class BlockDetailView(APIView):
    """Block with every version in full: this is the preview and the version history."""

    permission_classes = [GATE, REVIEW]

    def get(self, request, block_uuid):
        b = _block(block_uuid)
        if b is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        return _ok(block_row(b, with_versions=True))


class VersionCreateView(APIView):
    permission_classes = [GATE, REVIEW]

    def post(self, request, block_uuid):
        body = _body(request)
        when, err = _schedule(body)
        if err:
            return err
        try:
            with transaction.atomic():
                b = CmsBlock.objects.select_for_update().filter(uuid=block_uuid).first()
                if b is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                v = cms.add_version(b, user=request.user, content_en=body.get("content_en"),
                                    content_ar=body.get("content_ar"), note=str(body.get("note") or ""),
                                    publish_at=when)
                record_strict(request=request, action="cms.version_create", target=f"cms:{b.page}/{b.key}",
                              status_code=201, after={"version": v.number})
        except cms.CmsError as exc:
            return _cms_fail(exc)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(version_row(v, full=True), status.HTTP_201_CREATED)


class _VersionAction(ABC, APIView):
    action = ""

    @abstractmethod
    def run(self, request, version, body):  # returns the changed version
        """Change the version in place; raise cms.CmsError to refuse."""

    def post(self, request, block_uuid, number):
        body = _body(request)
        try:
            with transaction.atomic():
                v = (CmsVersion.objects.select_for_update().select_related("block")
                     .filter(block__uuid=block_uuid, number=number).first())
                if v is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                before = {"status": v.status}
                self.run(request, v, body)
                record_strict(request=request, action=self.action, target=f"cms:{v.block.page}/{v.block.key}",
                              status_code=200, reason=str(body.get("reason") or "")[:500], before=before,
                              after={"version": v.number, "status": v.status, "ai_generated": v.ai_generated})
        except cms.CmsError as exc:
            return _fail(exc.message, exc.code, status.HTTP_409_CONFLICT if exc.code in ("bad_state", "needs_approval")
                         else status.HTTP_400_BAD_REQUEST, exc.field)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(version_row(v, full=True))


class VersionApproveView(_VersionAction):
    permission_classes = [GATE, REVIEW]
    action = "cms.version_approve"

    def run(self, request, v, body):
        cms.approve(v, request.user)


class VersionPublishView(_VersionAction):
    permission_classes = [GATE, PUBLISH, RequiresStepUp]
    action = "cms.version_publish"

    def run(self, request, v, body):
        when, err = _schedule(body)
        if err:
            raise cms.CmsError("Use an ISO date and time with a time zone.", "validation_error", "publish_at")
        cms.publish(v, request.user, publish_at=when or v.publish_at)


class BlockRollbackView(APIView):
    permission_classes = [GATE, PUBLISH, RequiresStepUp]

    def post(self, request, block_uuid):
        body = _body(request)
        try:
            number = int(body.get("number"))
        except (TypeError, ValueError):
            return _fail("Give the version number to restore.", "validation_error", status.HTTP_400_BAD_REQUEST,
                         "number")
        try:
            with transaction.atomic():
                b = CmsBlock.objects.select_for_update().filter(uuid=block_uuid).first()
                if b is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                v = cms.rollback(b, number, request.user)
                record_strict(request=request, action="cms.rollback", target=f"cms:{b.page}/{b.key}",
                              status_code=200, reason=str(body.get("reason") or "")[:500],
                              after={"restored": number, "new_version": v.number})
        except cms.CmsError as exc:
            return _fail(exc.message, exc.code, status.HTTP_404_NOT_FOUND if exc.code == "not_found"
                         else status.HTTP_400_BAD_REQUEST)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(version_row(v, full=True), status.HTTP_201_CREATED)


class PublicBlocksView(APIView):
    """GET /api/v1/core/cms/blocks/?page=home&locale=en -> {"blocks": {key: content}}. Published content only."""

    permission_classes = [AllowAny]
    authentication_classes: list = []
    throttle_classes: list = []

    def get(self, request):
        page = str(request.query_params.get("page") or "").strip().lower()
        locale = "ar" if str(request.query_params.get("locale") or "en").lower().startswith("ar") else "en"
        blocks = cms.public_blocks(page, locale) if page and is_enabled(cms.FLAG, default=False) else {}
        resp = _ok({"page": page, "locale": locale, "blocks": blocks})
        resp["Cache-Control"] = "public, max-age=60"
        return resp

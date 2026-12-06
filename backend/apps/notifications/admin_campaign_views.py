"""Campaigns admin API (mounted in apps/core/admin_urls.py). Needs notifications.manage and the
`campaigns` switch (OFF by default). Every change writes an audit row.

GET/POST  /admin-api/campaigns/templates/
PUT/DELETE /admin-api/campaigns/templates/<id>/
POST      /admin-api/campaigns/templates/<id>/test/        send a test mail to the signed-in staff member
GET/POST  /admin-api/campaigns/sends/                      POST {template_id, segment_id, confirm_count}
                                                           confirm_count omitted: returns the audience size only
GET/POST  /admin-api/campaigns/sends/<id>/                 POST {action: "stop"}
"""
from __future__ import annotations

from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.views import APIView

from apps.core import rbac
from apps.core.audit import record
from apps.core.flags import FeatureEnabled
from apps.core.role_views import _body, _fail, _ok

from . import campaigns
from .models import CampaignSend, CampaignTemplate


def perms():
    return [rbac.HasAdminPermission("notifications.manage"), FeatureEnabled(campaigns.FLAG, default=False)]


def _tpl(t: CampaignTemplate) -> dict:
    return {"id": t.pk, "name": t.name, "kind": t.kind, "subject_en": t.subject_en, "body_en": t.body_en,
            "subject_ar": t.subject_ar, "body_ar": t.body_ar, "updated_at": t.updated_at.isoformat()}


def _send(s: CampaignSend) -> dict:
    return {"id": s.pk, "template_id": s.template_id, "template_name": s.template.name, "segment_id": s.segment_id,
            "kind": s.kind, "status": s.status, "audience_size": s.audience_size,
            "created_at": s.created_at.isoformat(), "counts": campaigns.counts(s)}


def _bad(exc: campaigns.CampaignError):
    return _fail("The request is not valid.", exc.code, status.HTTP_400_BAD_REQUEST, exc.field or None)


class TemplateListCreateView(APIView):
    permission_classes = perms()

    def get(self, request):
        return _ok({"templates": [_tpl(t) for t in CampaignTemplate.objects.all()[:200]]})

    def post(self, request):
        try:
            fields = campaigns.clean_template(_body(request))
            with transaction.atomic():
                t = CampaignTemplate.objects.create(created_by=request.user, **fields)
        except campaigns.CampaignError as exc:
            return _bad(exc)
        except IntegrityError:
            return _fail("A template with this name exists.", "name_taken", status.HTTP_409_CONFLICT, "name")
        record(request=request, action="campaign.template.create", target=f"campaign_template:{t.pk}")
        return _ok(_tpl(t), status.HTTP_201_CREATED)


class TemplateDetailView(APIView):
    permission_classes = perms()

    def put(self, request, template_id):
        t = CampaignTemplate.objects.filter(pk=template_id).first()
        if t is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        try:
            fields = campaigns.clean_template({**_tpl(t), **_body(request)})
            for k, v in fields.items():
                setattr(t, k, v)
            with transaction.atomic():
                t.save()
        except campaigns.CampaignError as exc:
            return _bad(exc)
        except IntegrityError:
            return _fail("A template with this name exists.", "name_taken", status.HTTP_409_CONFLICT, "name")
        record(request=request, action="campaign.template.update", target=f"campaign_template:{t.pk}")
        return _ok(_tpl(t))

    def delete(self, request, template_id):
        t = CampaignTemplate.objects.filter(pk=template_id).first()
        if t is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        if t.sends.exists():
            return _fail("A template that was sent cannot be deleted.", "template_used", status.HTTP_409_CONFLICT)
        t.delete()
        record(request=request, action="campaign.template.delete", target=f"campaign_template:{template_id}")
        return _ok({"deleted": True})


class TemplateTestView(APIView):
    permission_classes = perms()

    def post(self, request, template_id):
        t = CampaignTemplate.objects.filter(pk=template_id).first()
        if t is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        try:
            ok = campaigns.test_send(t, request.user)
        except campaigns.CampaignError as exc:
            return _bad(exc)
        record(request=request, action="campaign.template.test", target=f"campaign_template:{t.pk}",
               result="allowed" if ok else "error")
        if not ok:
            return _fail("The test mail could not be sent.", "send_failed", status.HTTP_502_BAD_GATEWAY)
        return _ok({"sent_to": request.user.email})


class SendListCreateView(APIView):
    permission_classes = perms()

    def get(self, request):
        rows = CampaignSend.objects.select_related("template")[:100]
        return _ok({"sends": [_send(s) for s in rows]})

    def post(self, request):
        from apps.analytics.models import Segment

        body = _body(request)
        t = CampaignTemplate.objects.filter(pk=body.get("template_id")).first()
        seg = Segment.objects.filter(pk=body.get("segment_id")).first()
        if t is None or seg is None:
            return _fail("Pick a template and a segment.", "bad_reference", status.HTTP_400_BAD_REQUEST)
        if "confirm_count" not in body:  # preview step
            return _ok({"audience_size": len(campaigns.audience(seg, t.kind)), "kind": t.kind})
        confirm = body["confirm_count"]
        if isinstance(confirm, bool) or not isinstance(confirm, int):
            return _fail("Type the audience size.", "count_mismatch", status.HTTP_400_BAD_REQUEST, "confirm_count")
        try:
            send = campaigns.start_send(t, seg, request.user, confirm)
        except campaigns.CampaignError as exc:
            return _bad(exc)
        record(request=request, action="campaign.send.start", target=f"campaign_send:{send.pk}",
               after={"template": t.pk, "segment": seg.pk, "audience": send.audience_size, "kind": send.kind})
        from .tasks import run_campaign_send

        run_campaign_send.delay(send.pk)
        return _ok(_send(send), status.HTTP_201_CREATED)


class SendDetailView(APIView):
    permission_classes = perms()

    def get(self, request, send_id):
        s = CampaignSend.objects.select_related("template").filter(pk=send_id).first()
        if s is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        return _ok(_send(s))

    def post(self, request, send_id):
        s = CampaignSend.objects.select_related("template").filter(pk=send_id).first()
        if s is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        if _body(request).get("action") != "stop":
            return _fail("Unknown action.", "bad_action", status.HTTP_400_BAD_REQUEST, "action")
        if s.status != "running":
            return _fail("Only a running send can be stopped.", "not_running", status.HTTP_409_CONFLICT)
        campaigns.stop_send(s)
        record(request=request, action="campaign.send.stop", target=f"campaign_send:{s.pk}")
        return _ok(_send(s))

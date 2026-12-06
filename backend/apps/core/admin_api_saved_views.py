"""P01: saved views API (per staff user, per module) under /admin-api/saved-views/.

Any signed-in staff user (IsStaff: an admin role plus the MFA gate) manages only their own rows.
Behind the switch `admin_saved_views` (default OFF).
"""
from __future__ import annotations

from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.views import APIView

from apps.core import saved_views as sv
from apps.core.admin_ops_views import IsStaff
from apps.core.flags import FeatureEnabled
from apps.core.models import SavedView
from apps.core.role_views import _body, _fail, _ok

GATE = FeatureEnabled(sv.FLAG, default=False)


def _err(exc: sv.ViewError):
    return _fail(exc.message, exc.code, status.HTTP_400_BAD_REQUEST, exc.field)


class SavedViewListCreateView(APIView):
    permission_classes = [GATE, IsStaff]

    def get(self, request):
        qs = SavedView.objects.filter(owner=request.user)
        module = request.query_params.get("module")
        if module:
            try:
                qs = qs.filter(module=sv.clean_module(module))
            except sv.ViewError as exc:
                return _err(exc)
        return _ok({"results": [sv.row(v) for v in qs[:200]]})

    def post(self, request):
        body = _body(request)
        try:
            module = sv.clean_module(body.get("module"))
            name = sv.clean_name(body.get("name"))
            params = sv.clean_params(body.get("params"))
            with transaction.atomic():
                if SavedView.objects.filter(owner=request.user, module=module).count() >= sv.MAX_PER_MODULE:
                    return _fail("You can keep up to 30 saved views per module.", "limit_reached",
                                 status.HTTP_400_BAD_REQUEST)
                v = SavedView.objects.create(owner=request.user, module=module, name=name, params=params)
        except sv.ViewError as exc:
            return _err(exc)
        except IntegrityError:
            return _fail("You already have a view with this name.", "duplicate", status.HTTP_409_CONFLICT, "name")
        return _ok(sv.row(v), status.HTTP_201_CREATED)


class SavedViewDetailView(APIView):
    permission_classes = [GATE, IsStaff]

    def delete(self, request, view_uuid):
        deleted, _ = SavedView.objects.filter(owner=request.user, uuid=view_uuid).delete()
        if not deleted:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        return _ok({"deleted": True})

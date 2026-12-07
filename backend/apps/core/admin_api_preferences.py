"""P01: GET and PUT /admin-api/me/preferences/ (any staff user; own row only; switch admin_ui_preferences)."""
from __future__ import annotations

from rest_framework import status
from rest_framework.views import APIView

from apps.core import ui_preferences as up
from apps.core.admin_ops_views import IsStaff
from apps.core.flags import FeatureEnabled
from apps.core.models import StaffUiPreference
from apps.core.role_views import _body, _fail, _ok


class PreferencesView(APIView):
    permission_classes = [FeatureEnabled(up.FLAG, default=False), IsStaff]

    def get(self, request):
        return _ok(up.as_dict(StaffUiPreference.objects.filter(user=request.user).first()))

    def put(self, request):
        try:
            values = up.clean(_body(request))
        except ValueError as exc:
            return _fail(f"Invalid value for {exc}.", "validation_error", status.HTTP_400_BAD_REQUEST, str(exc))
        pref, _ = StaffUiPreference.objects.update_or_create(user=request.user, defaults=values)
        return _ok(up.as_dict(pref))

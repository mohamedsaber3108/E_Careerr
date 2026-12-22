"""POST /api/v1/rashid/upgrade-moment/ {feature, lang?}: Rashid explains a plan limit (spec 14 E11).

Signed-in users only. 403 `feature_disabled` while the `rashid_upgrade_moments` switch is off (the normal upgrade
dialog then shows as before). Read only: it changes no plan, no limit and no data. The client sends the feature key
only; every number comes from the server. See apps/rashid/upgrade_moment.py.
"""
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.flags import FeatureEnabled
from apps.rashid import upgrade_moment


class UpgradeMomentView(APIView):
    permission_classes = [IsAuthenticated, FeatureEnabled(upgrade_moment.FLAG, default=False)]

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        feature = data.get("feature")
        if not isinstance(feature, str) or not feature or len(feature) > 64:
            return Response({"success": False, "data": None, "message": "Invalid feature.",
                             "errors": {"code": "invalid_feature"}}, status=400)
        lang = "ar" if data.get("lang") == "ar" else "en"
        return Response({"success": True, "data": upgrade_moment.build(request.user, feature, lang),
                         "message": "", "errors": None})

"""GET /api/v1/search/daily-picks/ (product rule 4). Signed-in users only.

Always answers 200 with a state, so the dashboard never shows an error toast for "not on" or "not on your plan":
  enabled=false  the daily_picks switch is off (or missing): the page hides the section.
  entitled=false the plan does not include it: the page shows an upgrade note (`upgrade` carries the options).
With entitlements_enforced off nobody is refused, the same as every other gated feature.
"""
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.flags import is_enabled
from apps.jobs.serializers import JobListSerializer
from apps.payments import entitlements as ent
from apps.search import daily_picks

FEATURE = "daily_picks"


def _state(**over):
    data = {"enabled": True, "entitled": True, "profile_ready": True, "date": str(daily_picks.today()),
            "picks": [], "upgrade": None}
    data.update(over)
    return Response({"success": True, "data": data, "message": "", "errors": None})


@extend_schema(tags=["Search"])
class DailyPicksView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        user = request.user
        if not is_enabled(FEATURE, user=user, default=False):
            return _state(enabled=False, entitled=False, profile_ready=False)
        try:
            ent.check_user(user, FEATURE)
        except ent.EntitlementDenied as denied:
            payload = getattr(denied, "errors_payload", {}) or {}
            if payload.get("code") == "feature_disabled":
                return _state(enabled=False, entitled=False, profile_ready=False)
            return _state(entitled=False, upgrade={
                "message": payload.get("message", ""),
                "options": payload.get("upgrade_options", []),
            })
        profile = getattr(user, "career_profile", None)
        if profile is None:
            return _state(profile_ready=False)
        picks = []
        for row in daily_picks.build_picks(profile, user):
            data = dict(JobListSerializer(row["job"], context={"request": request}).data)
            data.update({"match_score": row["score"], "matched_skills": row["matched"],
                         "missing_skills": row["missing"], "pick_reason": row["reason"]})
            picks.append(data)
        return _state(picks=picks)

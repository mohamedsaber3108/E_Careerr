"""GET /api/v1/analytics/daily-picks/: today's explained picks for the signed-in user.

Job seekers and admins only (employers get 403); 401 when signed out. 200 once the `daily_picks` switch is on
for the user (403 `feature_disabled` otherwise):

    {"success": true, "data": {
        "profile_ready": bool,          false: no career profile with skills yet, `picks` is empty
        "entitled": bool,               false: the plan lacks the feature (only when entitlements are enforced)
        "upgrade": null | {...},        the same body other gated features answer with 402 (code
                                        "upgrade_required", feature, upgrade_options[], labels)
        "picks": [{
            "job_id", "slug", "title", "company", "location", "day",
            "score",                    0 to 100
            "reasons": [str],           why this job
            "matched_skills": [str], "missing_skills": [str],
            "can_apply_direct": true    always true: only jobs with a verified, open employer link are picked
        }]}}
"""
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsJobSeeker
from apps.analytics import daily_picks
from apps.core.flags import FeatureEnabled


class IsCandidateOrAdmin(BasePermission):
    """Job seekers (the existing IsJobSeeker rule, legacy "user" role included) and admins. Employers get 403."""

    message = "Daily picks are for job seekers."

    def has_permission(self, request, view):
        user = request.user
        return bool(IsJobSeeker().has_permission(request, view) or (user and user.is_authenticated and user.role == "admin"))


class DailyPicksView(APIView):
    permission_classes = [IsAuthenticated, IsCandidateOrAdmin, FeatureEnabled(daily_picks.FLAG, default=False)]

    def get(self, request):
        user = request.user
        ready = daily_picks.profile_ready(user)
        ok, upgrade = daily_picks.entitlement(user)
        picks = daily_picks.present(user, daily_picks.build_for_user(user)) if ready and ok else []
        return Response({"success": True, "data": {
            "profile_ready": ready, "entitled": ok, "upgrade": upgrade, "picks": picks}})

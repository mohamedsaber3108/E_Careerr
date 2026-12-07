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
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsJobSeekerOrAdmin
from apps.analytics import daily_picks
from apps.core.flags import FeatureEnabled


IsCandidateOrAdmin = IsJobSeekerOrAdmin  # one candidate permission (P05): job seekers and admins, employers get 403


class DailyPicksView(APIView):
    permission_classes = [IsAuthenticated, IsJobSeekerOrAdmin, FeatureEnabled(daily_picks.FLAG, default=False)]

    def get(self, request):
        user = request.user
        ready = daily_picks.profile_ready(user)
        ok, upgrade = daily_picks.entitlement(user)
        picks = daily_picks.present(user, daily_picks.build_for_user(user)) if ready and ok else []
        return Response({"success": True, "data": {
            "profile_ready": ready, "entitled": ok, "upgrade": upgrade, "picks": picks}})

"""GET /api/v1/analytics/daily-plan/: today's plan for the signed-in user (spec 14 E2).

Job seekers and admins only (employers get 403); 401 when signed out. 200 once the `daily_plan` switch is on for
the user (403 `feature_disabled` otherwise):

    {"success": true, "data": {
        "profile_ready": bool,          false: no career profile with skills yet, `plan` is empty
        "entitled": bool,               false: the plan lacks the feature (only when entitlements are enforced)
        "upgrade": null | {...},        the same body other gated features answer with 402
        "plan": [{                      at most 3, best first
            "position", "job_id", "slug", "title", "company", "location", "day",
            "score",                    0 to 100
            "reasons": [str],           why this job
            "matched_skills": [str], "missing_skills": [str],
            "can_apply_direct": true,   always true: only jobs with a verified, open employer link are planned
            "cv": null | {"id", "title",
                          "basis": "skills" | "latest",   skills: the CV lists skills the job asks for
                          "skills": [str]}                 the shared skills (empty for "latest")
        }]}}

The plan only suggests. It never applies for the user.
"""
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsJobSeekerOrAdmin
from apps.analytics import daily_picks, daily_plan
from apps.core.flags import FeatureEnabled


class DailyPlanView(APIView):
    permission_classes = [IsAuthenticated, IsJobSeekerOrAdmin, FeatureEnabled(daily_plan.FLAG, default=False)]

    def get(self, request):
        user = request.user
        ready = daily_picks.profile_ready(user)
        ok, upgrade = daily_plan.entitlement(user)
        plan = daily_plan.present(user, daily_plan.build_for_user(user)) if ready and ok else []
        return Response({"success": True, "data": {
            "profile_ready": ready, "entitled": ok, "upgrade": upgrade, "plan": plan}})

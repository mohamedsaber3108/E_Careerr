"""GET /api/v1/analytics/daily-picks/: today's explained picks for the signed-in, entitled user.

403 `feature_disabled` while the `daily_picks` switch is off; 402-style plan refusal is left to the
entitlement layer: a user whose plan lacks the feature gets an empty list with `entitled: false`
so the page can show the upgrade prompt instead of an error."""
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.analytics import daily_picks
from apps.core.flags import FeatureEnabled


class DailyPicksView(APIView):
    permission_classes = [IsAuthenticated, FeatureEnabled(daily_picks.FLAG, default=False)]

    def get(self, request):
        if not daily_picks.entitled(request.user):
            return Response({"success": True, "data": {"entitled": False, "picks": []}})
        picks = daily_picks.build_for_user(request.user)
        return Response({"success": True, "data": {"entitled": True, "picks": [
            {"job_id": str(p.job_id), "slug": p.job.slug, "title": p.job.title,
             "company": p.job.company.name if p.job.company else "", "location": p.job.location or "",
             "score": p.score, "reasons": p.reasons, "day": p.day.isoformat()}
            for p in picks]}})

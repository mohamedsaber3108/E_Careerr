"""GET /api/v1/analytics/monthly-report/: the signed-in user's report for the last full month (FT-18).

Job seekers and admins only (employers get 403); 401 when signed out. 200 once the `monthly_report` switch is on for
the user (403 `feature_disabled` otherwise):

    {"success": true, "data": {
        "entitled": bool,               false: the plan lacks the feature (only when entitlements are enforced)
        "upgrade": null | {...},        the same body other gated features answer with 402
        "report": null | {              null: nothing to report yet, or not entitled
            "period_start", "period_end",
            "applications": {"saved", "opened", "applied", "interview", "offer", "on_board"},
            "skills": {"total", "added", "added_names", "verified", "previous_total"},
            "score": null | {"overall", "previous", "change", "dimensions", "weakest", "strongest"},
            "next_steps": [{"key", "link"}],
            "has_activity": bool}}}

Career data only. It never calls a model.
"""
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsJobSeekerOrAdmin
from apps.analytics import monthly_report
from apps.core.flags import FeatureEnabled


class MonthlyReportView(APIView):
    permission_classes = [IsAuthenticated, IsJobSeekerOrAdmin, FeatureEnabled(monthly_report.FLAG, default=False)]

    def get(self, request):
        user = request.user
        ok, upgrade = monthly_report.entitlement(user)
        report = monthly_report.get_or_build(user) if ok else None
        return Response({"success": True, "data": {
            "entitled": ok, "upgrade": upgrade, "report": monthly_report.present(report) if report else None}})

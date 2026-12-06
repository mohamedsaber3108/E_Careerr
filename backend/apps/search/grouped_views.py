"""GET /api/v1/search/grouped/ (spec 06 task 3). Signed-in users only; off unless new_job_page is on."""
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from apps.core.flags import FeatureEnabled
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.flags import is_enabled
from apps.jobs.serializers import JobListSerializer
from apps.search.grouped import GROUP_ORDER, build_groups


@extend_schema(tags=["Search"])
class GroupedJobsView(APIView):
    permission_classes = [IsAuthenticated, FeatureEnabled("job_search")]

    def get(self, request, *args, **kwargs):
        empty = {key: [] for key in GROUP_ORDER}
        if not is_enabled("new_job_page", user=request.user, default=False):
            return Response({"success": True, "data": {"enabled": False, "profile_ready": False, "groups": empty},
                             "message": "", "errors": None})
        profile = getattr(request.user, "career_profile", None)
        if profile is None:
            return Response({"success": True, "data": {"enabled": True, "profile_ready": False, "groups": empty},
                             "message": "", "errors": None})
        groups = build_groups(profile)
        out = {}
        for key, rows in groups.items():
            items = []
            for row in rows:
                data = dict(JobListSerializer(row["job"], context={"request": request}).data)
                data["match_score"] = row["score"]
                data["missing_skills"] = row["missing"]
                items.append(data)
            out[key] = items
        return Response({"success": True, "data": {"enabled": True, "profile_ready": True, "groups": out},
                         "message": "", "errors": None})

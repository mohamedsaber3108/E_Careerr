from django.core.cache import cache
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsAdminRole
from apps.jobs.direct_apply_metrics import build_report

CACHE_KEY = "admin:direct_apply_metrics:v1"
CACHE_SECONDS = 300
TOP_SOURCES = 50


class DirectApplyMetricsView(APIView):
    """Staff-only, read-only direct-apply health numbers (cached 5 minutes)."""

    permission_classes = [IsAdminRole]

    def get(self, request):
        data = cache.get(CACHE_KEY)
        if data is None:
            data = build_report()
            data["by_source"] = data["by_source"][:TOP_SOURCES]
            cache.set(CACHE_KEY, data, CACHE_SECONDS)
        return Response(data)

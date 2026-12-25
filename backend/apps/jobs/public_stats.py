"""GET /api/v1/public/stats/: the numbers the public pages show, counted from the same jobs the public list shows."""
from datetime import timedelta

from django.core.cache import cache
from django.db.models import Count
from django.utils import timezone
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.flags import FeatureEnabled
from apps.jobs.models import Company, Source
from apps.jobs.serializers import CompanySerializer
from apps.jobs.visibility import public_visible_jobs

CACHE_KEY = "public:stats:v1"
CACHE_SECONDS = 600


def build_stats() -> dict:
    now = timezone.now()
    jobs = public_visible_jobs().order_by()
    top = jobs.filter(company__is_active=True).values("company").annotate(n=Count("pk")).order_by("-n", "company").first()
    return {
        "open_jobs": jobs.count(),
        "companies": jobs.exclude(company=None).values("company").distinct().count(),
        "sources": Source.objects.filter(is_active=True).count(),
        "checked_24h": jobs.filter(apply_url_checked_at__gte=now - timedelta(hours=24)).count(),
        "top_company": {
            "company": CompanySerializer(Company.objects.get(pk=top["company"])).data,
            "open_jobs": top["n"],
        } if top else None,
        "as_of": now.isoformat(),
    }


class PublicStatsView(APIView):
    authentication_classes = []

    def get_permissions(self):
        return [AllowAny(), FeatureEnabled("job_search")()]

    @extend_schema(tags=["Jobs"], summary="Public numbers", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        data = cache.get(CACHE_KEY)
        if data is None:
            data = build_stats()
            cache.set(CACHE_KEY, data, CACHE_SECONDS)
        return Response({"success": True, "data": data, "message": "", "errors": None})

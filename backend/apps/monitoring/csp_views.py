"""POST /api/v1/monitoring/csp-report/: where the browser sends CSP violation reports (docs/CSP.md).

Public on purpose (browsers send reports without a sign-in). Answers 204 in every normal case so a page is never
slowed or told anything; 413 for a body over 8 KB; 429 past the throttle (30 a minute per address, 1000 a minute
in all). Counts only when the `csp_reports` switch is ON. Stores directive and blocked host, nothing else."""
from django.core.cache import cache
from rest_framework.authentication import BaseAuthentication
from rest_framework.parsers import BaseParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import client_ip
from apps.core.flags import is_enabled

from . import csp_reports

PER_IP = 30
IN_ALL = 1000


class _RawJSON(BaseParser):
    """Accept the content types browsers use for reports; the view reads the raw body itself."""

    media_type = "*/*"

    def parse(self, stream, media_type=None, parser_context=None):
        return None


class _NoAuth(BaseAuthentication):
    def authenticate(self, request):
        return None


def _over(key: str, limit: int) -> bool:
    cache.add(key, 0, 60)
    try:
        return cache.incr(key) > limit
    except ValueError:
        cache.set(key, 1, 60)
        return False


class CspReportView(APIView):
    authentication_classes = [_NoAuth]
    permission_classes = []
    parser_classes = [_RawJSON]
    throttle_classes = []

    def post(self, request):
        if int(request.META.get("CONTENT_LENGTH") or 0) > csp_reports.MAX_BODY:
            return Response(status=413)
        if _over("csp:rate:all", IN_ALL) or _over(f"csp:rate:{client_ip(request)}", PER_IP):
            return Response(status=429)
        if not is_enabled("csp_reports", default=False):
            return Response(status=204)
        raw = request._request.body[: csp_reports.MAX_BODY + 1]
        if len(raw) > csp_reports.MAX_BODY:
            return Response(status=413)
        csp_reports.record(csp_reports.parse(raw))
        return Response(status=204)

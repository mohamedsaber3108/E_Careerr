"""Ads API (FT-17).

    GET  /api/v1/ads/serve/?surface=<place>&lang=<ar|en>   the ads for this page view: {"ads": [...]}
    POST /api/v1/ads/impression/   {"creative": id, "surface": place}   counts one view
    GET  /api/v1/ads/click/<id>/?surface=<place>                       counts one click, then goes to the advertiser

Serve and impression: signed-in job seekers and admins only (employers get 403). Click: no sign-in (a page link cannot
carry the header), counts only. All three answer 403 `feature_disabled` while the master switch `ads` is off. A forbidden place (CV, interview, Rashid chat, apply flow...) or an unknown one answers 400 and never an ad.
Counts only: no user is stored. Counting shares the existing `analytics_events` rate limit.
"""
from django.http import HttpResponseRedirect
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.permissions import IsJobSeekerOrAdmin
from apps.ads import services
from apps.ads.models import AdCreative
from apps.core.flags import FeatureEnabled

PERMS = [IsAuthenticated, IsJobSeekerOrAdmin, FeatureEnabled(services.FLAG, default=False)]


def _bad_surface(surface):
    problem = services.surface_error(surface or "")
    if problem is None:
        return None
    message = ("Ads are never shown in this place." if problem == "forbidden" else "Unknown place.")
    return Response({"success": False, "data": None, "message": message, "errors": {"code": f"surface_{problem}"}}, status=400)


class ServeView(APIView):
    permission_classes = PERMS

    def get(self, request):
        surface = request.query_params.get("surface", "")
        refusal = _bad_surface(surface)
        if refusal:
            return refusal
        ads = services.serve(request.user, surface, request.query_params.get("lang", "en"), request=request)
        return Response({"success": True, "data": {"ads": ads}})


class ImpressionView(APIView):
    permission_classes = PERMS
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "analytics_events"

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        surface = data.get("surface") or ""
        refusal = _bad_surface(surface)
        if refusal:
            return refusal
        try:
            creative_id = int(data.get("creative"))
        except (TypeError, ValueError):
            return Response({"success": False, "data": None, "message": "Invalid creative.", "errors": {"code": "invalid_creative"}}, status=400)
        counted = services.record(creative_id, surface, "impressions")
        return Response({"success": True, "data": {"counted": counted}})


class ClickView(APIView):
    # A link in a page cannot carry the sign-in header, so the click needs no sign-in. It stores nothing about the
    # person, only a count, and it only ever redirects to the address saved with a live, approved ad.
    permission_classes = [AllowAny, FeatureEnabled(services.FLAG, default=False)]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "analytics_events"

    def get(self, request, creative_id: int):
        surface = request.query_params.get("surface", "")
        refusal = _bad_surface(surface)
        if refusal:
            return refusal
        if not services.record(creative_id, surface, "clicks"):
            return Response({"success": False, "data": None, "message": "This ad is not available.", "errors": {"code": "ad_unavailable"}}, status=404)
        # The address was validated when the ad was saved (https, not a blocked domain); it is read fresh here.
        url = AdCreative.objects.values_list("target_url", flat=True).get(pk=creative_id)
        return HttpResponseRedirect(url)

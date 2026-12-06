"""Spec 07 task 12: the public pricing page reads this, and nothing else, for plans, features and prices."""
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Plan


def _included(value) -> bool:
    """A cell is shown when the plan gives something: true, a non-zero limit, a level."""
    return value not in (None, False, 0, "")


class PublicCatalogueView(APIView):
    """GET ?audience=individual|employer. Only public, active, non-custom plans and only approved (active) prices.

    A plan the owner has not made public does not appear, and a plan with no approved price is listed
    without one (the page then asks for a quote). Nothing here sets or changes a price or who can see a plan.
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        plans = Plan.objects.filter(is_public=True, is_active=True, is_custom=False, company__isnull=True)
        audience = request.query_params.get("audience")
        if audience in ("individual", "employer"):
            plans = plans.filter(audience=audience)
        out = []
        for plan in plans.prefetch_related("plan_features__feature", "prices").order_by("audience", "sort", "slug"):
            features = [
                {"key": pf.feature.key, "type": pf.feature.type, "period": pf.feature.period,
                 "label_en": pf.feature.label_en, "label_ar": pf.feature.label_ar, "value": pf.value_json}
                for pf in plan.plan_features.all() if pf.feature.is_active and _included(pf.value_json)
            ]
            features.sort(key=lambda f: f["key"])
            prices = [{"interval": p.interval, "amount": p.amount, "currency": p.currency}
                      for p in plan.prices.all() if p.is_active]
            out.append({"slug": plan.slug, "name_en": plan.name_en, "name_ar": plan.name_ar,
                        "audience": plan.audience, "features": features, "prices": prices})
        return Response({"success": True, "data": {"plans": out}, "message": "", "errors": None})

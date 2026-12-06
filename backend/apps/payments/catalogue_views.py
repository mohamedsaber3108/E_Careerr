"""Spec 07 task 12: the public pricing page reads this, and nothing else, for plans, features and prices."""
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .catalogue_suggested import VAT_DEFAULT
from .models import Bundle, Feature, Package, Plan, PricingSetting


def _vat() -> dict:
    """The one VAT setting, as the pages show it: rate and, per audience, inclusive or exclusive."""
    value = {**VAT_DEFAULT, **(PricingSetting.objects.filter(key="vat").values_list("value_json", flat=True).first() or {})}
    mode = value.get("display_mode", "inclusive")
    override = {**{"individual": mode, "employer": mode}, **(value.get("audience_override") or {})}
    return {"rate_percent": value.get("rate_percent", 14), "display_mode": mode, "audience_override": override}


def purchase_open() -> bool:
    """True only when the `checkout` and `addon_checkout` switches are on and PAYMENTS_ENABLED is true."""
    from django.conf import settings

    from apps.core import flags

    return bool(getattr(settings, "PAYMENTS_ENABLED", False)
                and flags.is_enabled("checkout", default=False)
                and flags.is_enabled("addon_checkout", default=False))


def _labels(keys) -> dict:
    return {f.key: f for f in Feature.objects.filter(key__in=list(keys))}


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
        addons = []
        qs = Package.objects.filter(is_active=True, addon_spec__isnull=False).select_related("addon_spec")
        if audience in ("individual", "employer"):
            qs = qs.filter(audience=audience)
        feats = _labels({k for p in qs for k in p.addon_spec.grants_json})
        for p in qs.order_by("audience", "slug"):
            addons.append({"slug": p.slug, "name_en": p.name, "name_ar": p.addon_spec.name_ar,
                           "audience": p.audience, "amount": p.price_amount, "currency": p.currency,
                           "duration_days": p.addon_spec.duration_days,
                           "grants": [{"key": k, "amount": v, "label_en": feats[k].label_en if k in feats else k,
                                       "label_ar": feats[k].label_ar if k in feats else ""}
                                      for k, v in p.addon_spec.grants_json.items()]})
        bundles = [{"slug": b.slug, "name_en": b.name_en, "name_ar": b.name_ar, "amount": b.price_amount,
                    "currency": b.currency,
                    "items": [{"package": i.package.slug, "name_en": i.package.name, "quantity": i.quantity}
                              for i in b.items.select_related("package")]}
                   for b in Bundle.objects.filter(is_active=True).order_by("slug")]
        return Response({"success": True, "data": {"plans": out, "vat": _vat(), "addons": addons,
                                                   "bundles": bundles,
                                                   "purchase": {"addons": purchase_open()}}, "message": "", "errors": None})

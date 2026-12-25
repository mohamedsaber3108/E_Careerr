"""Spec 07 task 12: the public pricing page reads this, and nothing else, for plans, features and prices."""
import hashlib
import json

from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import flags

from . import catalogue_cache
from .catalogue_suggested import VAT_DEFAULT
from .models import Currency, Bundle, Feature, Package, Plan, PricingSetting


def _vat() -> dict:
    """The one VAT setting, as the pages show it: rate and, per audience, inclusive or exclusive."""
    value = {**VAT_DEFAULT, **(PricingSetting.objects.filter(key="vat").values_list("value_json", flat=True).first() or {})}
    mode = value.get("display_mode", "inclusive")
    override = {**{"individual": mode, "employer": mode}, **(value.get("audience_override") or {})}
    return {"rate_percent": value.get("rate_percent", 14), "display_mode": mode, "audience_override": override}


def purchase_open() -> bool:
    """True only when the `checkout` and `addon_checkout` switches are on and PAYMENTS_ENABLED is true."""
    from django.conf import settings

    return bool(getattr(settings, "PAYMENTS_ENABLED", False)
                and flags.is_enabled("checkout", default=False)
                and flags.is_enabled("addon_checkout", default=False))


def _labels(keys) -> dict:
    return {f.key: f for f in Feature.objects.filter(key__in=list(keys))}


def _included(value) -> bool:
    """A cell is shown when the plan gives something: true, a non-zero limit, a level."""
    return value not in (None, False, 0, "")


PUBLIC_CACHE = "public, max-age=60"
SIGNED_IN_CACHE = "private, no-store"


def _signed_in(request) -> bool:
    """A request that carries credentials. The body is the same for everyone, but it is not stored by shared caches."""
    from django.conf import settings

    if request.META.get("HTTP_AUTHORIZATION"):
        return True
    names = (getattr(settings, "AUTH_COOKIE_ACCESS", "ecareer_access"), getattr(settings, "AUTH_COOKIE_REFRESH", "ecareer_refresh"),
             getattr(settings, "SESSION_COOKIE_NAME", "sessionid"))
    return any(n in request.COOKIES for n in names)


def credit_uses() -> dict:
    """What credits buy, in human words: credits per short talk (ten messages) and per application kit."""
    from .entitlements import ai_credit_cost

    return {"talk": 10 * ai_credit_cost("rashid_message", 1), "application_kit": ai_credit_cost("application_kit", 10)}


def build(audience: str | None) -> dict:
    """The public catalogue for one audience filter. Reads only what an owner has approved and made live:
    public plans, their approved values, and prices that are switched on and have started."""
    from .catalogue_suggested import SUGGESTED_SOURCE
    from .price_schedule import live_prices
    from .sellable import LIVE, states

    plans = Plan.objects.filter(is_public=True, is_active=True, is_custom=False, company__isnull=True)
    if audience in ("individual", "employer"):
        plans = plans.filter(audience=audience)
    v2 = flags.is_enabled("plans_v2", default=False)
    live = {k for k, s in states(Feature.objects.values_list("key", flat=True)).items() if s == LIVE} if v2 else set()
    out = []
    for plan in plans.prefetch_related("plan_features__feature").order_by("audience", "sort", "slug"):
        features = [
            {"key": pf.feature.key, "type": pf.feature.type, "period": pf.feature.period,
             "label_en": pf.feature.label_en, "label_ar": pf.feature.label_ar, "value": pf.value_json}
            for pf in plan.plan_features.all()
            if pf.feature.is_active and _included(pf.value_json) and pf.source != SUGGESTED_SOURCE
        ]
        features.sort(key=lambda f: f["key"])
        extra = {}
        if v2:  # grouped, in page order, and only what works today
            order = {pf.feature.key: pf.feature for pf in plan.plan_features.all()}
            features = [{**f, "group": order[f["key"]].group or "more"} for f in features if f["key"] in live]
            features.sort(key=lambda f: (order[f["key"]].sort or 999, f["key"]))
            shown = {f["key"] for f in features}
            extra = {"tagline_en": plan.tagline_en, "tagline_ar": plan.tagline_ar, "highlight": plan.highlight,
                     "benefits": [k for k in plan.benefits if k in shown][:3]}
        prices = [{"interval": p.interval, "amount": p.amount, "currency": p.currency}
                  for p in live_prices(plan.prices.all())
                  if p.currency == Currency.EGP]  # the pages show one market until spec 16 picks it per visitor
        out.append({"slug": plan.slug, "name_en": plan.name_en, "name_ar": plan.name_ar,
                    "audience": plan.audience, "features": features, "prices": prices, **extra})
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
                                  for k, v in p.addon_spec.grants_json.items() if k != "plan"]})
    bundles = [{"slug": b.slug, "name_en": b.name_en, "name_ar": b.name_ar, "amount": b.price_amount,
                "currency": b.currency,
                "items": [{"package": i.package.slug, "name_en": i.package.name, "quantity": i.quantity}
                          for i in b.items.select_related("package")]}
               for b in Bundle.objects.filter(is_active=True).order_by("slug")]
    return {"plans": out, "vat": _vat(), "addons": addons, "bundles": bundles, **({"layout": 2, "credit_uses": credit_uses()} if v2 else {})}


class PublicCatalogueView(APIView):
    """GET ?audience=individual|employer. Only public, active, non-custom plans, their approved values, and prices
    that are approved, switched on and already in effect.

    A plan the owner has not made public does not appear, a plan with no live price is listed without one (the page
    then asks for a quote), a scheduled future price is invisible until its date, and a suggested value nobody has
    approved is left out. The body holds no user data, so it is cached for 60 seconds (cleared when a price or plan
    changes). An anonymous request gets an ETag and `Cache-Control: public, max-age=60`; one that carries
    credentials gets `private, no-store` and no ETag.
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        audience = request.query_params.get("audience")
        audience = audience if audience in ("individual", "employer") else None
        data = catalogue_cache.get(audience)
        if data is None:
            data = build(audience)
            catalogue_cache.put(audience, data)
        body = {"success": True, "data": {**data, "purchase": {"addons": purchase_open()}}, "message": "", "errors": None}
        signed_in = _signed_in(request)
        etag = None
        if not signed_in:
            etag = '"' + hashlib.md5(json.dumps(body, sort_keys=True, default=str).encode(), usedforsecurity=False).hexdigest() + '"'
            if request.META.get("HTTP_IF_NONE_MATCH") == etag:
                resp = Response(status=304)
                resp["ETag"], resp["Cache-Control"], resp["Vary"] = etag, PUBLIC_CACHE, "Authorization, Cookie"
                return resp
        resp = Response(body)
        resp["Cache-Control"] = SIGNED_IN_CACHE if signed_in else PUBLIC_CACHE
        resp["Vary"] = "Authorization, Cookie"
        if etag:
            resp["ETag"] = etag
        return resp

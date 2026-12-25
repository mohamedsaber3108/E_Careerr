"""
P02: admin control of add-ons, the SPRINT bundle and custom company packages.

Under /api/v1/payments/admin/pricing/ with `pricing.manage`, step-up for writes, a reason, and an audit row in
the same transaction (same rules as admin_pricing). Add-ons and bundles are created INACTIVE and are switched
ON only after a second approver (core.approvals); switching OFF is immediate. Editing a price or the grants of
an add-on that is already on is refused: switch it off first, so a live SKU never changes under a buyer.

A custom company package is a private Plan cloned from a template, with its own limits, assigned to one
company through a plan Grant (audited, revocable). Its price uses the normal price-version endpoint, which
needs a second approver.
"""
from __future__ import annotations

from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.views import APIView

from apps.core import approvals
from apps.core.role_views import _audit_down, _audited, _AuditWriteFailed, _body, _fail, _ok

from .admin_pricing import PERM, _Bad, _bad, _perms, _reason, clean_grant, clean_value, create_grant
from .catalogue_suggested import ADMIN_SOURCE
from .models import AddonSpec, Bundle, BundleItem, Feature, Package, Plan, PlanFeature

CUSTOM_TEMPLATE = "employer-custom-template"


def _int(body, key, minimum=0):
    v = body.get(key)
    if isinstance(v, bool) or not isinstance(v, int) or v < minimum:
        raise _Bad(f"{key}: a whole number, {minimum} or more.", "bad_value", key)
    return v


# ---------------------------------------------------------------- add-ons

def _addon_row(p: Package) -> dict:
    spec = getattr(p, "addon_spec", None)
    return {"uuid": str(p.uuid), "slug": p.slug, "name_en": p.name, "name_ar": spec.name_ar if spec else "",
            "audience": p.audience, "amount": p.price_amount, "currency": p.currency, "is_active": p.is_active,
            "grants": spec.grants_json if spec else {}, "duration_days": spec.duration_days if spec else None}


def _clean_grants(raw) -> dict:
    if not isinstance(raw, dict) or not raw:
        raise _Bad("grants: an object of feature key to a positive whole amount.", "bad_grants", "grants")
    known = set(Feature.objects.filter(key__in=list(raw), type="limit").values_list("key", flat=True))
    out = {}
    for key, amount in raw.items():
        if key not in known:
            raise _Bad(f"grants: {key} is not a limit feature.", "bad_grants", "grants")
        if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
            raise _Bad(f"grants: {key} needs a positive whole amount.", "bad_grants", "grants")
        out[key] = amount
    return out


def _execute_activate(req) -> dict:
    model, uuid = req.payload["model"], req.payload["uuid"]
    if model == "addon":
        if Package.objects.filter(uuid=uuid, price_amount__lte=0).exists():
            raise ValueError("an add-on needs a price before it is switched on")
        Package.objects.filter(uuid=uuid, addon_spec__isnull=False).update(is_active=True)
        # an older seed wrote an internal note here; it must not reach the public list
        Package.objects.filter(uuid=uuid, description__startswith="Add-on. Suggested price").update(description="")
    else:
        Bundle.objects.filter(uuid=uuid).update(is_active=True)
    from . import catalogue_cache

    catalogue_cache.invalidate()  # queryset updates send no signal
    return {"model": model, "uuid": uuid}


approvals.register(approvals.ApprovalAction(
    key="pricing.sku_activate", request_permission=PERM, approve_permission=PERM, execute=_execute_activate,
    risk="high"))


def _request_activation(request, model, obj, label, reason):
    return approvals.create_request(
        user=request.user, action="pricing.sku_activate", payload={"model": model, "uuid": str(obj.uuid)},
        summary=f"Switch on {model} {label}. {reason}", request=request)


class AddonListCreateView(APIView):
    def get_permissions(self):
        return _perms(self.request)

    def get(self, request):
        qs = Package.objects.filter(addon_spec__isnull=False).select_related("addon_spec").order_by("audience", "slug")
        return _ok({"addons": [_addon_row(p) for p in qs]})

    def post(self, request):
        body = _body(request)
        try:
            reason = _reason(body)
            slug = str(body.get("slug") or "").strip()
            name_en = str(body.get("name_en") or "").strip()
            audience = body.get("audience")
            if not slug.startswith("addon-") or not name_en or audience not in ("individual", "employer"):
                raise _Bad("slug (addon-...), name_en and audience are required.", "bad_addon", "slug")
            amount = _int(body, "amount")
            grants = _clean_grants(body.get("grants"))
            days = body.get("duration_days")
            if days is not None:
                days = _int(body, "duration_days", 1)
            with transaction.atomic():
                pkg = Package.objects.create(slug=slug, name=name_en, audience=audience, price_amount=amount,
                                             interval="one_time", is_active=False)
                AddonSpec.objects.create(package=pkg, grants_json=grants, duration_days=days,
                                         name_ar=str(body.get("name_ar") or "")[:120])
                pkg = Package.objects.select_related("addon_spec").get(pk=pkg.pk)
                _audited(request=request, action="pricing.addon.create", target=f"addon:{slug}", result="allowed",
                         status_code=201, reason=reason, before=None, after=_addon_row(pkg))
        except _Bad as e:
            return _bad(e)
        except IntegrityError:
            return _fail("An add-on with this slug exists.", "conflict", status.HTTP_409_CONFLICT, "slug")
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_addon_row(pkg), status.HTTP_201_CREATED)


class AddonDetailView(APIView):
    def get_permissions(self):
        return _perms(self.request)

    def patch(self, request, uuid):
        body = _body(request)
        approval = None
        try:
            reason = _reason(body)
            with transaction.atomic():
                pkg = (Package.objects.select_for_update().select_related("addon_spec")
                       .filter(uuid=uuid, addon_spec__isnull=False).first())
                if pkg is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                before = _addon_row(pkg)
                edits = {"name_en", "name_ar", "amount", "grants", "duration_days"} & set(body)
                if edits and pkg.is_active and body.get("is_active") is not False:
                    raise _Bad("Switch the add-on off before editing it.", "active_locked", "is_active")
                spec = pkg.addon_spec
                if "name_en" in body:
                    pkg.name = str(body["name_en"]).strip() or pkg.name
                if "name_ar" in body:
                    spec.name_ar = str(body["name_ar"] or "")[:120]
                if "amount" in body:
                    pkg.price_amount = _int(body, "amount")
                if "grants" in body:
                    spec.grants_json = _clean_grants(body["grants"])
                if "duration_days" in body:
                    spec.duration_days = None if body["duration_days"] is None else _int(body, "duration_days", 1)
                if body.get("is_active") is False:
                    pkg.is_active = False
                elif body.get("is_active") is True and not pkg.is_active:
                    approval = _request_activation(request, "addon", pkg, pkg.slug, reason)
                pkg.save()
                spec.save()
                pkg = Package.objects.select_related("addon_spec").get(pk=pkg.pk)
                _audited(request=request, action="pricing.addon.update", target=f"addon:{pkg.slug}",
                         result="allowed", status_code=200, reason=reason, before=before, after=_addon_row(pkg))
        except _Bad as e:
            return _bad(e)
        except approvals.ApprovalError as e:
            return _fail(str(e), e.code, status.HTTP_403_FORBIDDEN)
        except _AuditWriteFailed:
            return _audit_down()
        if approval:
            return _ok({**_addon_row(pkg), "approval_id": approval.pk, "status": "pending_approval"},
                       status.HTTP_202_ACCEPTED)
        return _ok(_addon_row(pkg))


# ---------------------------------------------------------------- bundles (SPRINT)

def _bundle_row(b: Bundle) -> dict:
    return {"uuid": str(b.uuid), "slug": b.slug, "name_en": b.name_en, "name_ar": b.name_ar,
            "amount": b.price_amount, "currency": b.currency, "is_active": b.is_active,
            "items": [{"package": i.package.slug, "quantity": i.quantity} for i in b.items.select_related("package")]}


def _clean_items(raw) -> list[tuple[Package, int]]:
    if not isinstance(raw, list) or not raw:
        raise _Bad("items: a list of {package, quantity}.", "bad_items", "items")
    out = []
    for item in raw:
        pkg = Package.objects.filter(slug=(item or {}).get("package")).first() if isinstance(item, dict) else None
        qty = item.get("quantity", 1) if isinstance(item, dict) else None
        if pkg is None or isinstance(qty, bool) or not isinstance(qty, int) or qty < 1:
            raise _Bad("items: every entry needs an existing package slug and a quantity of 1 or more.",
                       "bad_items", "items")
        out.append((pkg, qty))
    return out


class BundleListCreateView(APIView):
    def get_permissions(self):
        return _perms(self.request)

    def get(self, request):
        return _ok({"bundles": [_bundle_row(b) for b in Bundle.objects.order_by("slug")]})

    def post(self, request):
        body = _body(request)
        try:
            reason = _reason(body)
            slug = str(body.get("slug") or "").strip()
            name_en = str(body.get("name_en") or "").strip()
            if not slug or not name_en:
                raise _Bad("slug and name_en are required.", "bad_bundle", "slug")
            amount = _int(body, "amount")
            items = _clean_items(body.get("items"))
            with transaction.atomic():
                b = Bundle.objects.create(slug=slug, name_en=name_en, name_ar=str(body.get("name_ar") or "")[:120],
                                          price_amount=amount, is_active=False)
                BundleItem.objects.bulk_create([BundleItem(bundle=b, package=p, quantity=q) for p, q in items])
                _audited(request=request, action="pricing.bundle.create", target=f"bundle:{slug}", result="allowed",
                         status_code=201, reason=reason, before=None, after=_bundle_row(b))
        except _Bad as e:
            return _bad(e)
        except IntegrityError:
            return _fail("A bundle with this slug exists.", "conflict", status.HTTP_409_CONFLICT, "slug")
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_bundle_row(b), status.HTTP_201_CREATED)


class BundleDetailView(APIView):
    def get_permissions(self):
        return _perms(self.request)

    def patch(self, request, uuid):
        body = _body(request)
        approval = None
        try:
            reason = _reason(body)
            with transaction.atomic():
                b = Bundle.objects.select_for_update().filter(uuid=uuid).first()
                if b is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                before = _bundle_row(b)
                edits = {"name_en", "name_ar", "amount", "items"} & set(body)
                if edits and b.is_active and body.get("is_active") is not False:
                    raise _Bad("Switch the bundle off before editing it.", "active_locked", "is_active")
                if "name_en" in body:
                    b.name_en = str(body["name_en"]).strip() or b.name_en
                if "name_ar" in body:
                    b.name_ar = str(body["name_ar"] or "")[:120]
                if "amount" in body:
                    b.price_amount = _int(body, "amount")
                if "items" in body:
                    items = _clean_items(body["items"])
                    b.items.all().delete()
                    BundleItem.objects.bulk_create([BundleItem(bundle=b, package=p, quantity=q) for p, q in items])
                if body.get("is_active") is False:
                    b.is_active = False
                elif body.get("is_active") is True and not b.is_active:
                    approval = _request_activation(request, "bundle", b, b.slug, reason)
                b.save()
                _audited(request=request, action="pricing.bundle.update", target=f"bundle:{b.slug}",
                         result="allowed", status_code=200, reason=reason, before=before, after=_bundle_row(b))
        except _Bad as e:
            return _bad(e)
        except approvals.ApprovalError as e:
            return _fail(str(e), e.code, status.HTTP_403_FORBIDDEN)
        except _AuditWriteFailed:
            return _audit_down()
        if approval:
            return _ok({**_bundle_row(b), "approval_id": approval.pk, "status": "pending_approval"},
                       status.HTTP_202_ACCEPTED)
        return _ok(_bundle_row(b))


# ---------------------------------------------------------------- custom company packages

def _custom_row(p: Plan) -> dict:
    return {"uuid": str(p.uuid), "slug": p.slug, "name_en": p.name_en, "name_ar": p.name_ar,
            "company_id": p.company_id, "is_active": p.is_active,
            "features": {pf.feature.key: pf.value_json for pf in p.plan_features.all()},
            "prices": [{"interval": x.interval, "amount": x.amount, "version": x.version, "is_active": x.is_active}
                       for x in p.prices.all()],
            "assigned": p.company_id is not None and _live_assignment(p) is not None}


def _live_assignment(plan: Plan):
    from .models import Grant
    return Grant.objects.filter(target_type="company", target_id=str(plan.company_id), kind="plan", plan=plan,
                                revoked_at__isnull=True).first()


class CustomPackageListCreateView(APIView):
    def get_permissions(self):
        return _perms(self.request)

    def get(self, request):
        qs = Plan.objects.filter(is_custom=True, company__isnull=False).prefetch_related(
            "plan_features__feature", "prices")
        if request.query_params.get("company_id"):
            qs = qs.filter(company_id=request.query_params["company_id"])
        templates = Plan.objects.filter(is_custom=True, company__isnull=True).values_list("slug", flat=True)
        return _ok({"packages": [_custom_row(p) for p in qs.order_by("-created_at")[:200]],
                    "templates": list(templates)})

    def post(self, request):
        """{company_id, name_en, name_ar?, template?, limits?: {feature: value}, assign?: bool, reason}."""
        body = _body(request)
        try:
            reason = _reason(body)
            from apps.jobs.models import Company
            company = Company.objects.filter(pk=body.get("company_id")).first()
            if company is None:
                raise _Bad("Company not found.", "bad_package", "company_id")
            name_en = str(body.get("name_en") or "").strip()
            if not name_en:
                raise _Bad("name_en is required.", "bad_package", "name_en")
            template = Plan.objects.filter(slug=body.get("template") or CUSTOM_TEMPLATE, audience="employer",
                                           is_custom=True, company__isnull=True).first()
            if template is None:
                raise _Bad("Template plan not found.", "bad_package", "template")
            limits = body.get("limits") or {}
            if not isinstance(limits, dict):
                raise _Bad("limits must be an object.", "bad_package", "limits")
            feats = {f.key: f for f in Feature.objects.filter(key__in=list(limits), audience__in=("employer", "both"))}
            missing = [k for k in limits if k not in feats]
            if missing:
                raise _Bad(f"Unknown employer feature: {', '.join(missing)}.", "unknown_feature", "limits")
            cleaned = {k: clean_value(feats[k], v) for k, v in limits.items()}
            n = Plan.objects.filter(company=company, is_custom=True).count() + 1
            slug = f"custom-{company.pk}-{n}"
            with transaction.atomic():
                plan = Plan.objects.create(slug=slug, name_en=name_en, name_ar=str(body.get("name_ar") or "")[:120],
                                           audience="employer", is_public=False, is_custom=True, company=company,
                                           admin_edited=True)
                PlanFeature.objects.bulk_create([
                    PlanFeature(plan=plan, feature_id=pf.feature_id, value_json=pf.value_json, source=ADMIN_SOURCE)
                    for pf in template.plan_features.all()])
                for k, v in cleaned.items():
                    PlanFeature.objects.update_or_create(plan=plan, feature=feats[k],
                                                         defaults={"value_json": v, "source": ADMIN_SOURCE})
                _audited(request=request, action="pricing.custom_package.create", target=f"plan:{slug}",
                         result="allowed", status_code=201, reason=reason, before=None,
                         after={"company_id": company.pk, "template": template.slug, "limits": cleaned})
                if body.get("assign"):
                    create_grant({"target_type": "company", "target_id": str(company.pk), "kind": "plan",
                                  "plan": slug, "reason": reason}, granted_by=request.user)
                    _audited(request=request, action="pricing.custom_package.assign", target=f"plan:{slug}",
                             result="allowed", status_code=201, reason=reason, before=None,
                             after={"company_id": company.pk})
        except _Bad as e:
            return _bad(e)
        except IntegrityError:
            return _fail("A package with this slug exists.", "conflict", status.HTTP_409_CONFLICT, "slug")
        except _AuditWriteFailed:
            return _audit_down()
        plan = Plan.objects.prefetch_related("plan_features__feature", "prices").get(pk=plan.pk)
        return _ok(_custom_row(plan), status.HTTP_201_CREATED)


class CustomPackageAssignView(APIView):
    """POST {assign: true|false, reason}: give the package to its company, or take it away (revokes the grant)."""

    def get_permissions(self):
        return _perms(self.request)

    def post(self, request, uuid):
        body = _body(request)
        try:
            reason = _reason(body)
            with transaction.atomic():
                plan = Plan.objects.select_for_update().filter(uuid=uuid, is_custom=True,
                                                               company__isnull=False).first()
                if plan is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                current = _live_assignment(plan)
                if body.get("assign") is False:
                    if current is None:
                        raise _Bad("This package is not assigned.", "not_assigned", "assign")
                    from django.utils import timezone
                    current.revoked_at = timezone.now()
                    current.save(update_fields=["revoked_at", "updated_at"])
                    action = "pricing.custom_package.unassign"
                else:
                    if current is not None:
                        raise _Bad("This package is already assigned.", "already_assigned", "assign")
                    clean_grant({"target_type": "company", "target_id": str(plan.company_id), "kind": "plan",
                                 "plan": plan.slug, "reason": reason})
                    create_grant({"target_type": "company", "target_id": str(plan.company_id), "kind": "plan",
                                  "plan": plan.slug, "reason": reason}, granted_by=request.user)
                    action = "pricing.custom_package.assign"
                _audited(request=request, action=action, target=f"plan:{plan.slug}", result="allowed",
                         status_code=200, reason=reason, before=None, after={"company_id": plan.company_id})
        except _Bad as e:
            return _bad(e)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"slug": plan.slug, "assigned": body.get("assign") is not False})

"""
Spec 07 tasks 3 and 5 (first part): admin control of features, plans, the plan matrix, prices and grants.

All under /api/v1/payments/admin/pricing/ and needs `pricing.manage` (rbac). Writes need step-up auth,
a reason, and write their audit row in the same transaction (503 and rollback if it cannot be written).

A new price is created INACTIVE and activated only after a second staff member approves it
(core.approvals). Grants to one user or company apply at once; grants to a segment or to everyone also
need a second approver. Nothing here seeds or changes a live price.
"""
from __future__ import annotations

import uuid as uuid_mod
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.views import APIView

from apps.accounts.mfa import RequiresStepUp
from apps.analytics import segments
from apps.analytics.models import Segment
from apps.core import approvals, rbac
from apps.core.models import FeatureFlag
from apps.core.role_views import _audit_down, _audited, _AuditWriteFailed, _body, _fail, _ok

from . import catalogue_cache, catalogue_switches, entitlements as ent, price_schedule
from .catalogue_suggested import ADMIN_SOURCE, SUGGESTED_SOURCE
from .models import (AddonSpec, Currency, Feature, Grant, Package, Plan, PlanFeature, PlanPrice, PricingSetting)

PERM = "pricing.manage"
SETTING_KEYS = ("ai_credit_weights", "vat", "max_discount_percent")
VAT_MODES = ("inclusive", "exclusive")
VAT_AUDIENCES = ("individual", "employer")
SEGMENT_PREFIXES = ("audience:", "plan:")
SAVED_SEGMENT_PREFIX = "segment:"
MAX_SEGMENT_GRANTS = 5000


class _Bad(Exception):
    def __init__(self, message, code="invalid", field=None):
        super().__init__(message)
        self.message, self.code, self.field = message, code, field


def _bad(e: _Bad):
    return _fail(e.message, e.code, status.HTTP_400_BAD_REQUEST, e.field)


def _reason(body) -> str:
    reason = str(body.get("reason") or "").strip()
    if not reason:
        raise _Bad("A reason is required.", "reason_required", "reason")
    return reason[:300]


def _perms(request, write_methods=("POST", "PUT", "PATCH", "DELETE")):
    perms = [rbac.HasAdminPermission(PERM)()]
    if request.method in write_methods:
        perms.append(RequiresStepUp())
    return perms


def clean_value(feature: Feature, value):
    """Check a matrix value against the feature type. Returns the value to store."""
    t = feature.type
    if t == "bool":
        if not isinstance(value, bool):
            raise _Bad(f"{feature.key}: must be true or false.", "bad_value", feature.key)
        return value
    if t == "limit":
        if isinstance(value, bool) or not isinstance(value, int) or value < -1:
            raise _Bad(f"{feature.key}: a whole number, -1 for unlimited, 0 for not included.", "bad_value", feature.key)
        return value
    if t == "enum":
        if value not in (feature.enum_values or []):
            raise _Bad(f"{feature.key}: one of {feature.enum_values}.", "bad_value", feature.key)
        return value
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _Bad(f"{feature.key}: a number.", "bad_value", feature.key)
    return value


def _feature_row(f: Feature) -> dict:
    return {"uuid": str(f.uuid), "key": f.key, "type": f.type, "period": f.period, "audience": f.audience,
            "enum_values": f.enum_values, "label_en": f.label_en, "label_ar": f.label_ar,
            "description": f.description, "legacy_field": f.legacy_field, "is_active": f.is_active}


def _effective_at(raw):
    """None (now) or a future aware datetime within a year. Raises _Bad."""
    if raw in (None, ""):
        return None
    when = parse_datetime(str(raw))
    if when is None:
        raise _Bad("effective_at must be an ISO date and time.", "bad_price", "effective_at")
    if timezone.is_naive(when):
        when = timezone.make_aware(when)
    now = timezone.now()
    if when <= now:
        raise _Bad("effective_at must be in the future. Leave it out to apply the price once approved.", "bad_price",
                   "effective_at")
    if when > now + timedelta(days=366):
        raise _Bad("effective_at is more than a year away.", "bad_price", "effective_at")
    return when


def _price_row(p: PlanPrice) -> dict:
    return {"uuid": str(p.uuid), "interval": p.interval, "amount": p.amount, "currency": p.currency,
            "version": p.version, "is_active": p.is_active, "package": p.package.slug if p.package_id else None,
            "grandfather_existing": p.grandfather_existing,
            "approved_at": p.approved_at.isoformat() if p.approved_at else None,
            "scheduled": bool(p.approved_at and not p.is_active and p.valid_from > timezone.now()),
            "valid_from": p.valid_from.isoformat(), "valid_to": p.valid_to.isoformat() if p.valid_to else None}


def _plan_row(p: Plan) -> dict:
    return {"uuid": str(p.uuid), "slug": p.slug, "name_en": p.name_en, "name_ar": p.name_ar,
            "audience": p.audience, "is_public": p.is_public, "is_custom": p.is_custom,
            "company_id": p.company_id, "sort": p.sort, "is_active": p.is_active,
            "features": {pf.feature.key: pf.value_json for pf in p.plan_features.all()},
            "feature_sources": {pf.feature.key: pf.source for pf in p.plan_features.all() if pf.source},
            "prices": [_price_row(x) for x in p.prices.all()]}


def _grant_row(g: Grant) -> dict:
    return {"uuid": str(g.uuid), "target_type": g.target_type, "target_id": g.target_id, "kind": g.kind,
            "feature": g.feature.key if g.feature_id else None, "plan": g.plan.slug if g.plan_id else None,
            "payload": g.payload_json, "reason": g.reason,
            "expires_at": g.expires_at.isoformat() if g.expires_at else None,
            "revoked_at": g.revoked_at.isoformat() if g.revoked_at else None,
            "granted_by": g.granted_by.email if g.granted_by_id else "", "created_at": g.created_at.isoformat()}


class FeatureListCreateView(APIView):
    def get_permissions(self):
        return _perms(self.request)

    def get(self, request):
        switches = dict(FeatureFlag.objects.filter(key__in=list(Feature.objects.values_list("key", flat=True)))
                        .values_list("key", "is_enabled"))
        # a feature with no switch row counts as on
        return _ok({"features": [_feature_row(f) | {"switch_enabled": switches.get(f.key, True)}
                                 for f in Feature.objects.all()],
                    "enforced": ent.enforced()})

    def post(self, request):
        body = _body(request)
        try:
            reason = _reason(body)
            key = str(body.get("key") or "").strip()
            ftype = body.get("type")
            if not key or ftype not in {c for c, _ in Feature.Type.choices}:
                raise _Bad("key and a valid type are required.", "bad_feature", "key")
            label_en = str(body.get("label_en") or "").strip()
            if not label_en:
                raise _Bad("label_en is required.", "bad_feature", "label_en")
            with transaction.atomic():
                f = Feature.objects.create(
                    key=key, type=ftype, period=body.get("period") or "none", audience=body.get("audience") or "both",
                    enum_values=body.get("enum_values") or [], label_en=label_en,
                    label_ar=str(body.get("label_ar") or ""), description=str(body.get("description") or ""))
                catalogue_switches.ensure_switch(f)
                _audited(request=request, action="pricing.feature.create", target=f"feature:{key}",
                         result="allowed", status_code=201, reason=reason, before=None, after=_feature_row(f))
        except _Bad as e:
            return _bad(e)
        except IntegrityError:
            return _fail("A feature with this key exists.", "conflict", status.HTTP_409_CONFLICT, "key")
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_feature_row(f), status.HTTP_201_CREATED)


class FeatureDetailView(APIView):
    def get_permissions(self):
        return _perms(self.request)

    def patch(self, request, uuid):
        body = _body(request)
        try:
            reason = _reason(body)
            with transaction.atomic():
                f = Feature.objects.select_for_update().filter(uuid=uuid).first()
                if f is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                before = _feature_row(f)
                for field in ("label_en", "label_ar", "description", "is_active", "audience", "period"):
                    if field in body:
                        setattr(f, field, body[field])
                if "enum_values" in body and isinstance(body["enum_values"], list):
                    f.enum_values = body["enum_values"]
                f.save()
                _audited(request=request, action="pricing.feature.update", target=f"feature:{f.key}",
                         result="allowed", status_code=200, reason=reason, before=before, after=_feature_row(f))
        except _Bad as e:
            return _bad(e)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_feature_row(f))


class FeatureSwitchView(APIView):
    """POST {enabled: bool, reason}: the kill switch of one feature. Off blocks it for everyone, grants included."""

    def get_permissions(self):
        return _perms(self.request)

    def post(self, request, uuid):
        body = _body(request)
        try:
            reason = _reason(body)
            if not isinstance(body.get("enabled"), bool):
                raise _Bad("enabled: true or false.", "bad_switch", "enabled")
            with transaction.atomic():
                f = Feature.objects.filter(uuid=uuid).first()
                if f is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                flag = catalogue_switches.ensure_switch(f)
                flag = FeatureFlag.objects.select_for_update().get(pk=flag.pk)
                before = {"enabled": flag.is_enabled}
                flag.is_enabled = body["enabled"]
                flag.save()
                _audited(request=request, action="pricing.feature.switch", target=f"feature:{f.key}",
                         result="allowed", status_code=200, reason=reason, before=before,
                         after={"enabled": flag.is_enabled})
        except _Bad as e:
            return _bad(e)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"key": f.key, "enabled": flag.is_enabled})


class PlanListCreateView(APIView):
    def get_permissions(self):
        return _perms(self.request)

    def get(self, request):
        qs = Plan.objects.prefetch_related("plan_features__feature", "prices__package")
        return _ok({"plans": [_plan_row(p) for p in qs]})

    def post(self, request):
        """Create a plan, or clone one with `clone_from` (a slug). Always created private."""
        body = _body(request)
        try:
            reason = _reason(body)
            slug = str(body.get("slug") or "").strip()
            name_en = str(body.get("name_en") or "").strip()
            if not slug or not name_en:
                raise _Bad("slug and name_en are required.", "bad_plan", "slug")
            source = None
            if body.get("clone_from"):
                source = Plan.objects.filter(slug=body["clone_from"]).first()
                if source is None:
                    raise _Bad("clone_from not found.", "bad_plan", "clone_from")
            audience = (source.audience if source else body.get("audience")) or "individual"
            if audience not in ("individual", "employer"):
                raise _Bad("audience must be individual or employer.", "bad_plan", "audience")
            company_id = body.get("company_id")
            with transaction.atomic():
                plan = Plan.objects.create(
                    slug=slug, name_en=name_en, name_ar=str(body.get("name_ar") or ""), audience=audience,
                    is_public=False, is_custom=bool(company_id) or bool(source and source.is_custom),
                    company_id=company_id or None, admin_edited=True)
                if source:
                    PlanFeature.objects.bulk_create([
                        PlanFeature(plan=plan, feature_id=pf.feature_id, value_json=pf.value_json)
                        for pf in source.plan_features.all()])
                _audited(request=request, action="pricing.plan.create", target=f"plan:{slug}", result="allowed",
                         status_code=201, reason=reason, before=None,
                         after={"slug": slug, "clone_from": source.slug if source else None, "company_id": company_id})
        except _Bad as e:
            return _bad(e)
        except IntegrityError:
            return _fail("A plan with this slug exists, or the company does not.", "conflict",
                         status.HTTP_409_CONFLICT, "slug")
        except _AuditWriteFailed:
            return _audit_down()
        plan = Plan.objects.prefetch_related("plan_features__feature", "prices__package").get(pk=plan.pk)
        return _ok(_plan_row(plan), status.HTTP_201_CREATED)


class PlanDetailView(APIView):
    def get_permissions(self):
        return _perms(self.request)

    def patch(self, request, uuid):
        body = _body(request)
        try:
            reason = _reason(body)
            with transaction.atomic():
                plan = Plan.objects.select_for_update().filter(uuid=uuid).first()
                if plan is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                before = {k: getattr(plan, k) for k in ("name_en", "name_ar", "is_public", "is_active", "sort")}
                if body.get("is_public") is True and not plan.prices.filter(is_active=True).exists() \
                        and plan.slug not in ("individual-free", "employer-free"):
                    raise _Bad("A paid plan needs an approved active price before it is public.", "no_active_price",
                               "is_public")
                for field in ("name_en", "name_ar", "is_public", "is_active", "sort"):
                    if field in body:
                        setattr(plan, field, body[field])
                plan.admin_edited = True
                plan.save()
                after = {k: getattr(plan, k) for k in before}
                _audited(request=request, action="pricing.plan.update", target=f"plan:{plan.slug}",
                         result="allowed", status_code=200, reason=reason, before=before, after=after)
        except _Bad as e:
            return _bad(e)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(after | {"uuid": str(plan.uuid), "slug": plan.slug})


class PlanApproveSuggestedView(APIView):
    """POST {reason}: the owner accepts the suggested values on this plan as they are. Changes no value."""

    def get_permissions(self):
        return _perms(self.request)

    def post(self, request, uuid):
        body = _body(request)
        try:
            reason = _reason(body)
            with transaction.atomic():
                plan = Plan.objects.select_for_update().filter(uuid=uuid).first()
                if plan is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                cells = plan.plan_features.filter(source=SUGGESTED_SOURCE)
                keys = sorted(cells.values_list("feature__key", flat=True))
                if not keys:
                    return _fail("There are no suggested values on this plan.", "nothing_to_approve",
                                 status.HTTP_409_CONFLICT)
                cells.update(source=ADMIN_SOURCE)
                catalogue_cache.invalidate()  # a queryset update sends no signal
                plan.admin_edited = True
                plan.save(update_fields=["admin_edited", "updated_at"])
                _audited(request=request, action="pricing.matrix.approve_suggested", target=f"plan:{plan.slug}",
                         result="allowed", status_code=200, reason=reason, before={"source": SUGGESTED_SOURCE},
                         after={"source": ADMIN_SOURCE, "features": keys})
        except _Bad as e:
            return _bad(e)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"plan": plan.slug, "approved": len(keys), "features": keys})


class PlanMatrixView(APIView):
    """PUT {values: {feature_key: value}, reason}: set the plan's cells. A null value removes the cell."""

    def get_permissions(self):
        return _perms(self.request)

    def put(self, request, uuid):
        body = _body(request)
        values = body.get("values")
        try:
            reason = _reason(body)
            if not isinstance(values, dict) or not values:
                raise _Bad("values must be an object of feature keys.", "bad_values", "values")
            with transaction.atomic():
                plan = Plan.objects.select_for_update().filter(uuid=uuid).first()
                if plan is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                feats = {f.key: f for f in Feature.objects.filter(key__in=list(values))}
                missing = [k for k in values if k not in feats]
                if missing:
                    raise _Bad(f"Unknown feature: {', '.join(missing)}.", "unknown_feature", "values")
                before = {pf.feature.key: pf.value_json for pf in plan.plan_features.select_related("feature")
                          if pf.feature.key in values}
                after = {}
                for key, raw in values.items():
                    if raw is None:
                        PlanFeature.objects.filter(plan=plan, feature=feats[key]).delete()
                        continue
                    v = clean_value(feats[key], raw)
                    PlanFeature.objects.update_or_create(plan=plan, feature=feats[key], defaults={"value_json": v, "source": ADMIN_SOURCE})
                    after[key] = v
                plan.admin_edited = True
                plan.save(update_fields=["admin_edited", "updated_at"])
                _audited(request=request, action="pricing.matrix.update", target=f"plan:{plan.slug}",
                         result="allowed", status_code=200, reason=reason, before=before, after=after)
        except _Bad as e:
            return _bad(e)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"plan": plan.slug, "values": after})


def _execute_price(req) -> dict:
    return price_schedule.approve_price(req.payload["price_id"])


def _execute_mass_grant(req) -> dict:
    made = create_grants(req.payload, granted_by=req.requested_by)
    return {"grant": str(made[0].uuid), "count": len(made)}


approvals.register(approvals.ApprovalAction(
    key="pricing.price_activate", request_permission=PERM, approve_permission=PERM, execute=_execute_price,
    risk="high", solo_after_minutes=approvals.SOLO_DELAY_MINUTES))
approvals.register(approvals.ApprovalAction(
    key="pricing.mass_grant", request_permission=PERM, approve_permission=PERM, execute=_execute_mass_grant,
    risk="high"))


class PlanPriceView(APIView):
    """POST {interval, amount, package?, reason}: a new price VERSION, inactive until a second person approves."""

    def get_permissions(self):
        return _perms(self.request)

    def post(self, request, uuid):
        body = _body(request)
        try:
            reason = _reason(body)
            interval = body.get("interval")
            amount = body.get("amount")
            if interval not in {c for c, _ in PlanPrice.INTERVALS}:
                raise _Bad("Unknown interval.", "bad_price", "interval")
            currency = body.get("currency", Currency.EGP)
            if currency not in Currency.values:
                raise _Bad("Unknown currency.", "bad_price", "currency")
            if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0:
                raise _Bad("amount is a whole number of piastres, 0 or more.", "bad_price", "amount")
            with transaction.atomic():
                plan = Plan.objects.select_for_update().filter(uuid=uuid).first()
                if plan is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                package = None
                if body.get("package"):
                    package = Package.objects.filter(slug=body["package"]).first()
                    if package is None:
                        raise _Bad("package not found.", "bad_price", "package")
                else:
                    prev = plan.prices.filter(interval=interval, currency=currency).exclude(package=None).first()
                    package = prev.package if prev else None
                latest = plan.prices.filter(interval=interval, currency=currency).aggregate(m=Max("version"))["m"] or 0
                effective = _effective_at(body.get("effective_at"))
                grandfather = body.get("grandfather_existing", True)
                if not isinstance(grandfather, bool):
                    raise _Bad("grandfather_existing must be true or false.", "bad_price", "grandfather_existing")
                price = PlanPrice.objects.create(plan=plan, interval=interval, amount=amount, currency=currency,
                                                 version=latest + 1,
                                                 package=package, is_active=False, created_by=request.user,
                                                 grandfather_existing=grandfather,
                                                 **({"valid_from": effective} if effective else {}))
                _audited(request=request, action="pricing.price.propose", target=f"plan:{plan.slug} {interval}",
                         result="allowed", status_code=201, reason=reason, before=None,
                         after={"version": price.version, "amount": amount, "currency": currency,
                                "grandfather_existing": grandfather,
                                "effective_at": effective.isoformat() if effective else None})
                req = approvals.create_request(
                    user=request.user, action="pricing.price_activate", payload={"price_id": price.pk},
                    summary=(f"Price {plan.slug} {interval} v{price.version}: {amount} minor units {currency}"
                             f"{' from ' + effective.date().isoformat() if effective else ''}. {reason}"),
                    request=request)
        except _Bad as e:
            return _bad(e)
        except approvals.ApprovalError as e:
            return _fail(str(e), e.code, status.HTTP_403_FORBIDDEN)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"price": _price_row(price), "approval_id": req.pk}, status.HTTP_201_CREATED)


def saved_segment_members(target_id: str) -> tuple[Segment, list[int]]:
    """The saved analytics.Segment behind `segment:<id>` and the ids of its members right now. Raises _Bad.

    A saved-segment grant is a SNAPSHOT taken when it is approved: one user grant per member. The safer choice
    for a mass grant: the approver approves a fixed audience, and editing the definition or users drifting into
    the segment later cannot widen it. Segments hold users only, so a company is never a member.
    """
    raw = target_id[len(SAVED_SEGMENT_PREFIX):]
    seg = Segment.objects.filter(pk=int(raw)).first() if raw.isdigit() else None
    if seg is None:
        raise _Bad("Saved segment not found.", "bad_grant", "target_id")
    try:
        ids = list(segments.queryset(seg.definition).values_list("pk", flat=True).distinct()[:MAX_SEGMENT_GRANTS + 1])
    except segments.SegmentError:
        raise _Bad("The saved segment definition is not valid.", "bad_grant", "target_id")
    if not ids:
        raise _Bad("The saved segment has no members.", "bad_grant", "target_id")
    if len(ids) > MAX_SEGMENT_GRANTS:
        raise _Bad(f"The saved segment has more than {MAX_SEGMENT_GRANTS} members.", "bad_grant", "target_id")
    return seg, ids


def create_grant(data: dict, granted_by) -> Grant:
    """Validate and store one grant. Raises _Bad. Used by the direct path and by the approval executor."""
    if str(data.get("target_id") or "").startswith(SAVED_SEGMENT_PREFIX) and data.get("target_type") == "segment":
        raise _Bad("A saved-segment grant is stored per member: use create_grants.", "bad_grant", "target_id")
    return Grant.objects.create(granted_by=granted_by, **clean_grant(data))


def create_grants(data: dict, granted_by) -> list[Grant]:
    """create_grant, plus saved segments: one user grant per member, all sharing payload.batch and payload.segment."""
    fields = clean_grant(data)
    if not (fields["target_type"] == "segment" and fields["target_id"].startswith(SAVED_SEGMENT_PREFIX)):
        return [Grant.objects.create(granted_by=granted_by, **fields)]
    seg, ids = saved_segment_members(fields["target_id"])
    batch = uuid_mod.uuid4().hex
    base = {k: v for k, v in fields.items() if k not in ("target_type", "target_id", "payload_json", "reason")}
    payload = {**fields["payload_json"], "segment": seg.pk, "batch": batch}
    reason = f"[{seg.name}] {fields['reason']}"[:300]
    return Grant.objects.bulk_create([Grant(target_type="user", target_id=str(i), payload_json=payload,
                                            reason=reason, granted_by=granted_by, **base) for i in ids])


def clean_grant(data: dict) -> dict:
    """Validate a grant request and return the Grant fields. Raises _Bad."""
    target_type = data.get("target_type")
    target_id = str(data.get("target_id") or "").strip()
    kind = data.get("kind")
    if target_type not in {c for c, _ in Grant.Target.choices}:
        raise _Bad("Unknown target_type.", "bad_grant", "target_type")
    if kind not in {c for c, _ in Grant.Kind.choices}:
        raise _Bad("Unknown kind.", "bad_grant", "kind")
    if target_type == "all":
        target_id = ""
    elif not target_id:
        raise _Bad("target_id is required.", "bad_grant", "target_id")
    if target_type == "user" and not get_user_model().objects.filter(pk=target_id).exists():
        raise _Bad("User not found.", "bad_grant", "target_id")
    if target_type == "company":
        from apps.jobs.models import Company
        if not Company.objects.filter(pk=target_id).exists():
            raise _Bad("Company not found.", "bad_grant", "target_id")
    if target_type == "segment" and not target_id.startswith(SEGMENT_PREFIXES + (SAVED_SEGMENT_PREFIX,)):
        raise _Bad("A segment is audience:<name>, plan:<slug> or segment:<saved segment id>.", "bad_grant",
                   "target_id")
    if target_type == "segment" and target_id.startswith(SAVED_SEGMENT_PREFIX):
        saved_segment_members(target_id)  # unknown id, bad definition, empty or too large: refuse now
    feature = plan = None
    payload = data.get("payload") if isinstance(data.get("payload"), dict) else {}
    spec = None
    if kind == "addon":
        spec = AddonSpec.objects.select_related("package").filter(package__slug=data.get("addon")).first()
        if spec is None or not spec.grants_json:
            raise _Bad("add-on not found.", "bad_grant", "addon")
        # Snapshot of what the add-on gives now, like a purchase: a later edit of the spec changes nobody.
        payload = {"package": spec.package.slug, "grants": dict(spec.grants_json)}
    elif kind == "plan":
        plan = Plan.objects.filter(slug=data.get("plan")).first()
        if plan is None:
            raise _Bad("plan not found.", "bad_grant", "plan")
    elif kind != "addon":
        key = "ai_credits" if kind == "ai_credits" else data.get("feature")
        feature = Feature.objects.filter(key=key).first()
        if feature is None:
            raise _Bad("feature not found.", "bad_grant", "feature")
        if kind in ("extra_limit", "ai_credits"):
            amount = payload.get("amount")
            if feature.type != "limit" or isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
                raise _Bad("A limit feature and a positive whole amount are required.", "bad_grant", "payload")
            payload = {"amount": amount}
        elif kind == "feature_override":
            if "value" not in payload:
                raise _Bad("payload.value is required.", "bad_grant", "payload")
            payload = {"value": clean_value(feature, payload["value"])}
    reason = str(data.get("reason") or "").strip()
    if not reason:
        raise _Bad("A reason is required.", "reason_required", "reason")
    expires_at = None
    if data.get("expires_at"):
        expires_at = parse_datetime(str(data["expires_at"]))
        if expires_at is None:
            raise _Bad("expires_at must be an ISO date and time.", "bad_expiry", "expires_at")
        if timezone.is_naive(expires_at):
            expires_at = timezone.make_aware(expires_at)
        if expires_at <= timezone.now():
            raise _Bad("expires_at must be in the future.", "bad_expiry", "expires_at")
    elif spec is not None and spec.duration_days:
        expires_at = timezone.now() + timedelta(days=spec.duration_days)  # the add-on's own period
    return dict(target_type=target_type, target_id=target_id, kind=kind, feature=feature, plan=plan,
                payload_json=payload, reason=reason[:300], expires_at=expires_at)


class GrantListCreateView(APIView):
    def get_permissions(self):
        return _perms(self.request)

    def get(self, request):
        qs = Grant.objects.select_related("feature", "plan", "granted_by")
        for param, field in (("target_type", "target_type"), ("target_id", "target_id")):
            if request.query_params.get(param):
                qs = qs.filter(**{field: request.query_params[param]})
        if request.query_params.get("live") == "1":
            qs = qs.filter(revoked_at__isnull=True)
        return _ok({"grants": [_grant_row(g) for g in qs[:200]]})

    def post(self, request):
        body = _body(request)
        mass = body.get("target_type") in ("segment", "all")
        try:
            if mass:
                clean_grant(body)  # refuse a bad request now, not when the approver clicks
        except _Bad as e:
            return _bad(e)
        if mass:
            try:
                with transaction.atomic():
                    req = approvals.create_request(
                        user=request.user, action="pricing.mass_grant", payload={k: body.get(k) for k in (
                            "target_type", "target_id", "kind", "feature", "plan", "addon", "payload", "reason",
                            "expires_at")},
                        summary=f"Grant {body.get('kind')} to {body.get('target_type')} {body.get('target_id') or ''}: "
                                f"{str(body.get('reason'))[:120]}", request=request)
            except approvals.ApprovalError as e:
                return _fail(str(e), e.code, status.HTTP_403_FORBIDDEN)
            except _AuditWriteFailed:
                return _audit_down()
            return _ok({"approval_id": req.pk, "status": "pending_approval"}, status.HTTP_202_ACCEPTED)
        try:
            with transaction.atomic():
                g = create_grant(body, granted_by=request.user)
                _audited(request=request, action="pricing.grant.create", target=f"{g.target_type}:{g.target_id}",
                         result="allowed", status_code=201, reason=g.reason, before=None,
                         after={"kind": g.kind, "payload": g.payload_json,
                                "expires_at": g.expires_at.isoformat() if g.expires_at else None})
        except _Bad as e:
            return _bad(e)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_grant_row(g), status.HTTP_201_CREATED)


class GrantRevokeView(APIView):
    def get_permissions(self):
        return _perms(self.request)

    def delete(self, request, uuid):
        try:
            reason = _reason(_body(request))
            with transaction.atomic():
                g = Grant.objects.select_for_update().filter(uuid=uuid, revoked_at__isnull=True).first()
                if g is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                g.revoked_at = timezone.now()
                g.save(update_fields=["revoked_at", "updated_at"])
                _audited(request=request, action="pricing.grant.revoke", target=f"{g.target_type}:{g.target_id}",
                         result="allowed", status_code=200, reason=reason, before={"kind": g.kind}, after=None)
        except _Bad as e:
            return _bad(e)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"uuid": str(g.uuid)})


def _clean_vat(value: dict) -> dict:
    """One VAT setting: rate, display mode, and a per-audience override that defaults to the display mode."""
    mode = value.get("display_mode", "inclusive")
    if mode not in VAT_MODES:
        raise _Bad("display_mode is inclusive or exclusive.", "bad_setting", "display_mode")
    override = value.get("audience_override") or {}
    if not isinstance(override, dict) or any(k not in VAT_AUDIENCES or v not in VAT_MODES
                                             for k, v in override.items()):
        raise _Bad("audience_override: individual and employer, each inclusive or exclusive.", "bad_setting",
                   "audience_override")
    return {"rate_percent": value["rate_percent"], "display_mode": mode,
            "audience_override": {a: override.get(a, mode) for a in VAT_AUDIENCES}}


class SettingsView(APIView):
    """GET all pricing settings; PUT {key, value, reason} for `ai_credit_weights` or `vat`."""

    def get_permissions(self):
        return _perms(self.request)

    def get(self, request):
        from .promotion_margin import max_discount_percent
        max_discount_percent()  # creates the row with its default on first read
        rows = {s.key: s.value_json for s in PricingSetting.objects.filter(key__in=SETTING_KEYS)}
        flag = FeatureFlag.objects.filter(key=ent.ENFORCE_FLAG).first()
        return _ok({"settings": rows, "enforcement_flag": {"key": ent.ENFORCE_FLAG,
                                                           "exists": flag is not None,
                                                           "enabled": bool(flag and flag.is_enabled)}})

    def put(self, request):
        body = _body(request)
        try:
            reason = _reason(body)
            key, value = body.get("key"), body.get("value")
            if key not in SETTING_KEYS or not isinstance(value, dict):
                raise _Bad("key must be ai_credit_weights, vat or max_discount_percent, value an object.", "bad_setting", "key")
            if key == "ai_credit_weights":
                if not value or any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in value.values()):
                    raise _Bad("Every weight is a whole number, 0 or more.", "bad_setting", "value")
            elif key == "max_discount_percent":
                pct = value.get("percent")
                if isinstance(pct, bool) or not isinstance(pct, int) or not 0 <= pct <= 100:
                    raise _Bad("percent is a whole number between 0 and 100.", "bad_setting", "value")
                value = {"percent": pct}
            else:
                rate = value.get("rate_percent")
                if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not 0 <= rate <= 100:
                    raise _Bad("rate_percent is between 0 and 100.", "bad_setting", "value")
                value = _clean_vat(value)
            with transaction.atomic():
                row, _ = PricingSetting.objects.get_or_create(key=key)
                before = row.value_json
                row.value_json, row.updated_by = value, request.user
                row.save()
                _audited(request=request, action="pricing.setting.update", target=f"pricing_setting:{key}",
                         result="allowed", status_code=200, reason=reason, before=before, after=value)
        except _Bad as e:
            return _bad(e)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"key": key, "value": value})


class SubjectEntitlementsView(APIView):
    """What a user or a company can actually do, and why: GET subject/<user|company>/<id>/."""

    def get_permissions(self):
        return _perms(self.request)

    def get(self, request, subject_type, subject_id):
        if subject_type not in ("user", "company"):
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        s = ent.Subject(subject_type, str(subject_id))
        if ent._object_for(s) is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        return _ok(ent.snapshot(s))


class SubjectSearchView(APIView):
    """GET ?type=user|company&q=...: up to 20 matches (id and a label) to pick a subject for the entitlement view."""

    def get_permissions(self):
        return _perms(self.request)

    def get(self, request):
        kind = request.query_params.get("type")
        q = request.query_params.get("q", "").strip()
        if kind not in ("user", "company") or len(q) < 2:
            return _fail("type (user or company) and q of 2+ characters are required.", "bad_search",
                         status.HTTP_400_BAD_REQUEST, "q")
        if kind == "user":
            from django.db.models import Q
            qs = get_user_model().objects.filter(
                Q(email__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q)).order_by("email")[:20]
            rows = [{"id": str(u.pk), "label": u.email} for u in qs]
        else:
            from apps.jobs.models import Company
            rows = [{"id": str(c.pk), "label": c.name}
                    for c in Company.objects.filter(name__icontains=q).order_by("name")[:20]]
        return _ok({"type": kind, "results": rows})

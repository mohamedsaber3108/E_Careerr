"""
Spec 07 task 7: admin control of coupons, promotions, student verification and the referral program.

Under /api/v1/payments/admin/pricing/ and needs `pricing.manage` (same rules as admin_pricing: step-up for
writes, a reason, audit row in the same transaction).

Switching a coupon or promotion ON is a mass promotion, so it needs a second approver (core.approvals).
Switching one OFF, and every other edit, is immediate. A new coupon or promotion always starts OFF.
"""
from __future__ import annotations

import os

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.views import APIView

from apps.core import approvals
from apps.core.role_views import _audit_down, _audited, _AuditWriteFailed, _body, _fail, _ok

from . import promotion_margin, promotions, student_evidence
from .admin_pricing import PERM, _Bad, _bad, _perms, _reason
from .models import Coupon, Package, Plan, PricingSetting, Promotion, StudentVerification

COUPON_FIELDS = ("start_at", "expires_at", "max_redemptions", "per_user_limit", "audience", "first_purchase_only",
                 "min_amount", "stackable")
PROMO_FIELDS = ("start_at", "end_at", "max_redemptions", "per_user_limit", "budget_cap", "audience", "months",
                "requires", "value")


def _dt(value, field):
    if value in (None, ""):
        return None
    parsed = parse_datetime(str(value))
    if parsed is None:
        raise _Bad(f"{field}: not a date and time.", "bad_date", field)
    return parsed if timezone.is_aware(parsed) else timezone.make_aware(parsed)


def _int(value, field, minimum=0):
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise _Bad(f"{field}: a whole number, {minimum} or more.", "bad_number", field)
    return value


def _audience(value):
    if value not in ("", "individual", "employer"):
        raise _Bad("audience: individual, employer or empty.", "bad_audience", "audience")
    return value


def _coupon_row(c: Coupon) -> dict:
    return {"uuid": str(c.uuid), "code": c.code, "discount_type": c.discount_type, "value": c.value,
            "active": c.active, "start_at": c.start_at.isoformat() if c.start_at else None,
            "expires_at": c.expires_at.isoformat() if c.expires_at else None,
            "max_redemptions": c.max_redemptions, "per_user_limit": c.per_user_limit, "audience": c.audience,
            "packages": list(c.packages.values_list("slug", flat=True)),
            "first_purchase_only": c.first_purchase_only, "min_amount": c.min_amount, "stackable": c.stackable,
            "used": promotions.coupon_uses(c), "paid_uses": c.times_redeemed}


def _promo_row(p: Promotion) -> dict:
    return {"uuid": str(p.uuid), "code": p.code, "kind": p.kind, "value": p.value, "audience": p.audience,
            "plan": p.plan.slug if p.plan_id else None, "months": p.months, "requires": p.requires,
            "addon_slug": p.addon_slug, "needs_payment_method": p.needs_payment_method,
            "max_redemptions": p.max_redemptions, "per_user_limit": p.per_user_limit, "budget_cap": p.budget_cap,
            "budget_used": p.budget_used, "spent_or_reserved": promotions.promotion_spend(p),
            "start_at": p.start_at.isoformat() if p.start_at else None,
            "end_at": p.end_at.isoformat() if p.end_at else None, "is_active": p.is_active,
            "used": promotions.promotion_uses(p)}


def _execute_activate(req) -> dict:
    model = req.payload["model"]
    if model == "referral":
        PricingSetting.objects.update_or_create(key="referral_program", defaults={"value_json": req.payload["value"]})
        return {"model": model}
    if model == "coupon_batch":
        n = Coupon.objects.filter(batch=req.payload["batch"]).update(active=True)
        return {"model": model, "batch": req.payload["batch"], "switched_on": n}
    uuid = req.payload["uuid"]
    if model == "coupon":
        Coupon.objects.filter(uuid=uuid).update(active=True)
    else:
        Promotion.objects.filter(uuid=uuid).update(is_active=True)
    return {"model": model, "uuid": uuid}


approvals.register(approvals.ApprovalAction(
    key="pricing.promotion_activate", request_permission=PERM, approve_permission=PERM,
    execute=_execute_activate, risk="high"))


def _execute_referral_reward(req) -> dict:
    """Runs on the second person's approval. A referral rewarded meanwhile is not rewarded again."""
    try:
        status_, ref = promotions.manual_reward_referral(req.payload["referral"], approved=True)
    except promotions.PromotionError as e:
        return {"referral": req.payload["referral"], "not_rewarded": e.reason}
    return {"referral": str(ref.pk), "status": status_}


approvals.register(approvals.ApprovalAction(
    key="pricing.referral_reward", request_permission=PERM, approve_permission=PERM,
    execute=_execute_referral_reward, risk="high"))


def _request_activation(request, model: str, obj, code: str, reason: str):
    return approvals.create_request(
        user=request.user, action="pricing.promotion_activate", payload={"model": model, "uuid": str(obj.uuid)},
        summary=f"Switch on {model} {code}. {reason}", request=request)


class CouponListCreateView(APIView):
    def get_permissions(self):
        return _perms(self.request)

    def get(self, request):
        return _ok({"coupons": [_coupon_row(c) for c in Coupon.objects.order_by("-created_at")[:300]]})

    def post(self, request):
        body = _body(request)
        try:
            reason = _reason(body)
            code = str(body.get("code") or "").strip().upper()
            dtype = body.get("discount_type")
            if not code or dtype not in ("percent", "fixed"):
                raise _Bad("code and discount_type (percent or fixed) are required.", "bad_coupon", "code")
            value = _int(body.get("value"), "value", 1)
            if dtype == "percent" and value > 100:
                raise _Bad("value: a percent is 1 to 100.", "bad_coupon", "value")
            fields = clean_coupon(body)
            with transaction.atomic():
                c = Coupon.objects.create(code=code, discount_type=dtype, value=value, active=False, **fields)
                slugs = body.get("packages") or []
                if slugs:
                    c.packages.set(Package.objects.filter(slug__in=slugs))
                _audited(request=request, action="pricing.coupon.create", target=f"coupon:{code}", result="allowed",
                         status_code=201, reason=reason, before=None, after=_coupon_row(c))
        except _Bad as e:
            return _bad(e)
        except IntegrityError:
            return _fail("A coupon with this code exists.", "conflict", status.HTTP_409_CONFLICT, "code")
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_coupon_row(c), status.HTTP_201_CREATED)


def clean_coupon(body) -> dict:
    out = {}
    for f in ("start_at", "expires_at"):
        if f in body:
            out[f] = _dt(body[f], f)
    for f in ("max_redemptions", "per_user_limit", "min_amount"):
        if f in body:
            out[f] = _int(body[f], f)
    if "audience" in body:
        out["audience"] = _audience(body["audience"])
    for f in ("first_purchase_only", "stackable"):
        if f in body:
            if not isinstance(body[f], bool):
                raise _Bad(f"{f}: true or false.", "bad_bool", f)
            out[f] = body[f]
    return out


class CouponDetailView(APIView):
    """PATCH rule fields, `packages`, and `active`: false is immediate, true needs a second approver."""

    def get_permissions(self):
        return _perms(self.request)

    def patch(self, request, uuid):
        body = _body(request)
        try:
            reason = _reason(body)
            fields = clean_coupon(body)
            with transaction.atomic():
                c = Coupon.objects.select_for_update().filter(uuid=uuid).first()
                if c is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                before = _coupon_row(c)
                for k, v in fields.items():
                    setattr(c, k, v)
                if body.get("active") is False:
                    c.active = False
                if body.get("active") is True and not c.active and c.discount_type == "percent":
                    problem = promotion_margin.activation_problem("percent", c.value)
                    if problem:
                        raise _Bad(problem, "discount_too_high", "active")
                c.save()
                if "packages" in body:
                    c.packages.set(Package.objects.filter(slug__in=body.get("packages") or []))
                _audited(request=request, action="pricing.coupon.update", target=f"coupon:{c.code}",
                         result="allowed", status_code=200, reason=reason, before=before, after=_coupon_row(c))
                approval = None
                if body.get("active") is True and not c.active:
                    approval = _request_activation(request, "coupon", c, c.code, reason)
        except _Bad as e:
            return _bad(e)
        except approvals.ApprovalError as e:
            return _fail(str(e), e.code, status.HTTP_403_FORBIDDEN)
        except _AuditWriteFailed:
            return _audit_down()
        data = _coupon_row(c)
        if approval:
            return _ok({**data, "approval_id": approval.pk, "status": "pending_approval"}, status.HTTP_202_ACCEPTED)
        return _ok(data)


class PromotionListCreateView(APIView):
    def get_permissions(self):
        return _perms(self.request)

    def get(self, request):
        return _ok({"promotions": [_promo_row(p) for p in Promotion.objects.select_related("plan").order_by("code")]})

    def post(self, request):
        body = _body(request)
        try:
            reason = _reason(body)
            code = str(body.get("code") or "").strip().upper()
            kind = body.get("kind")
            if not code or kind not in {c for c, _ in Promotion.Kind.choices}:
                raise _Bad("code and a valid kind are required.", "bad_promotion", "kind")
            fields = clean_promotion(body, kind)
            with transaction.atomic():
                p = Promotion.objects.create(code=code, kind=kind, is_active=False, **fields)
                _audited(request=request, action="pricing.promotion.create", target=f"promotion:{code}",
                         result="allowed", status_code=201, reason=reason, before=None, after=_promo_row(p))
        except _Bad as e:
            return _bad(e)
        except IntegrityError:
            return _fail("A promotion with this code exists.", "conflict", status.HTTP_409_CONFLICT, "code")
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_promo_row(p), status.HTTP_201_CREATED)


def clean_promotion(body, kind, creating=True) -> dict:
    out = {}
    for f in ("start_at", "end_at"):
        if f in body:
            out[f] = _dt(body[f], f)
    for f in ("max_redemptions", "per_user_limit", "budget_cap", "months", "value"):
        if f in body:
            out[f] = _int(body[f], f)
    if "audience" in body:
        out["audience"] = _audience(body["audience"])
    if "requires" in body:
        if body["requires"] and body["requires"] not in promotions.REQUIREMENTS:
            raise _Bad(f"requires: one of {sorted(promotions.REQUIREMENTS)} or empty.", "bad_requires", "requires")
        out["requires"] = body["requires"] or ""
    if "plan" in body:
        plan = Plan.objects.filter(slug=body["plan"]).first() if body["plan"] else None
        if body["plan"] and plan is None:
            raise _Bad("plan: not found.", "bad_plan", "plan")
        out["plan"] = plan
    if kind == "percent" and out.get("value", 1) > 100:
        raise _Bad("value: a percent is 0 to 100.", "bad_promotion", "value")
    if creating and kind == "trial" and ("value" not in out or out["value"] < 1 or not out.get("plan")):
        raise _Bad("A trial needs a plan and a number of days (value).", "bad_promotion", "value")
    if "addon_slug" in body:
        out["addon_slug"] = str(body["addon_slug"] or "")[:80]
    if "needs_payment_method" in body:
        out["needs_payment_method"] = bool(body["needs_payment_method"])
    return out


class PromotionDetailView(APIView):
    """PATCH rule fields and `is_active`: false is immediate, true needs a second approver."""

    def get_permissions(self):
        return _perms(self.request)

    def patch(self, request, uuid):
        body = _body(request)
        try:
            reason = _reason(body)
            with transaction.atomic():
                p = Promotion.objects.select_for_update().filter(uuid=uuid).first()
                if p is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                fields = clean_promotion(body, p.kind, creating=False)
                before = _promo_row(p)
                for k, v in fields.items():
                    setattr(p, k, v)
                if p.kind == "trial" and (p.value < 1 or p.plan_id is None):
                    raise _Bad("A trial needs a plan and a number of days (value).", "bad_promotion", "value")
                if body.get("is_active") is False:
                    p.is_active = False
                if body.get("is_active") is True and not p.is_active:
                    problem = promotion_margin.activation_problem(p.kind, p.value, p)
                    if problem:
                        raise _Bad(problem, "discount_too_high", "is_active")
                p.save()
                _audited(request=request, action="pricing.promotion.update", target=f"promotion:{p.code}",
                         result="allowed", status_code=200, reason=reason, before=before, after=_promo_row(p))
                approval = None
                if body.get("is_active") is True and not p.is_active:
                    approval = _request_activation(request, "promotion", p, p.code, reason)
        except _Bad as e:
            return _bad(e)
        except approvals.ApprovalError as e:
            return _fail(str(e), e.code, status.HTTP_403_FORBIDDEN)
        except _AuditWriteFailed:
            return _audit_down()
        data = _promo_row(p)
        if approval:
            return _ok({**data, "approval_id": approval.pk, "status": "pending_approval"}, status.HTTP_202_ACCEPTED)
        return _ok(data)


class PromotionMarginView(APIView):
    """GET: per plan price, the discounted price, VAT and margin kept, and whether the discount cap is exceeded."""

    def get_permissions(self):
        return _perms(self.request)

    def get(self, request, uuid):
        p = Promotion.objects.select_related("plan").filter(uuid=uuid).first()
        if p is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        return _ok(promotion_margin.preview(p))


def _verification_row(v: StudentVerification) -> dict:
    return {"uuid": str(v.uuid), "user": v.user.email, "institution": v.institution,
            "evidence_ref": v.evidence_ref, "has_evidence": student_evidence.path_for(v.evidence_ref) is not None,
            "status": v.status, "decision_note": v.decision_note,
            "decided_by": v.decided_by.email if v.decided_by_id else "",
            "decided_at": v.decided_at.isoformat() if v.decided_at else None,
            "expires_at": v.expires_at.isoformat() if v.expires_at else None,
            "created_at": v.created_at.isoformat()}


class StudentVerificationListView(APIView):
    def get_permissions(self):
        return _perms(self.request)

    def get(self, request):
        qs = StudentVerification.objects.select_related("user", "decided_by").order_by("created_at")
        wanted = request.query_params.get("status", "pending")
        if wanted != "all":
            qs = qs.filter(status=wanted)
        return _ok({"verifications": [_verification_row(v) for v in qs[:200]]})


class StudentVerificationDecideView(APIView):
    """POST {approve: bool, note?, reason}. One staff member decides; the audit row names them."""

    def get_permissions(self):
        return _perms(self.request)

    def post(self, request, uuid):
        body = _body(request)
        try:
            reason = _reason(body)
            if not isinstance(body.get("approve"), bool):
                raise _Bad("approve: true or false.", "bad_decision", "approve")
            v = StudentVerification.objects.filter(uuid=uuid).first()
            if v is None:
                return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
            with transaction.atomic():
                row = promotions.decide_student_verification(v, body["approve"], request.user, body.get("note", ""))
                _audited(request=request, action="pricing.student.decide", target=f"student:{row.user_id}",
                         result="allowed", status_code=200, reason=reason, before={"status": "pending"},
                         after={"status": row.status})
        except _Bad as e:
            return _bad(e)
        except promotions.PromotionError as e:
            return _fail(str(e), e.reason, status.HTTP_409_CONFLICT)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_verification_row(row))


class StudentEvidenceDownloadView(APIView):
    """GET: stream the evidence file to staff with pricing.manage. Every download is audited; the owner has no route."""

    def get_permissions(self):
        return _perms(self.request)

    def get(self, request, uuid):
        from django.http import FileResponse

        v = StudentVerification.objects.filter(uuid=uuid).first()
        path = student_evidence.path_for(v.evidence_ref) if v else None
        if path is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        try:
            with transaction.atomic():
                _audited(request=request, action="pricing.student.evidence_download", target=f"student:{v.user_id}",
                         result="allowed", status_code=200, reason="", before=None, after={"verification": str(v.uuid)})
        except _AuditWriteFailed:
            return _audit_down()
        name = os.path.basename(path)
        resp = FileResponse(open(path, "rb"), content_type=student_evidence.content_type(name))
        resp["Content-Disposition"] = f'attachment; filename="evidence-{v.uuid}.{name.rsplit(".", 1)[-1]}"'
        resp["X-Content-Type-Options"] = "nosniff"
        resp["Cache-Control"] = "private, no-store"
        return resp


def clean_referral(value) -> dict:
    if not isinstance(value, dict):
        raise _Bad("value: an object.", "bad_setting", "value")
    cfg = {**promotions.REFERRAL_DEFAULTS, **value}
    for f in ("enabled", "both_sides"):
        if not isinstance(cfg[f], bool):
            raise _Bad(f"{f}: true or false.", "bad_setting", f)
    months = _int(cfg["reward_months"], "reward_months", 1)
    cap = _int(cfg["yearly_cap_months"], "yearly_cap_months", months)
    if months > 12:
        raise _Bad("reward_months: 12 at most.", "bad_setting", "reward_months")
    if not Plan.objects.filter(slug=cfg["reward_plan"], audience="individual").exists():
        raise _Bad("reward_plan: an individual plan slug.", "bad_setting", "reward_plan")
    return {"enabled": cfg["enabled"], "reward_plan": cfg["reward_plan"], "reward_months": months,
            "both_sides": cfg["both_sides"], "yearly_cap_months": cap}


class ReferralProgramView(APIView):
    """GET the program; PUT {value, reason}. Turning it ON needs a second approver; everything else is immediate."""

    def get_permissions(self):
        return _perms(self.request)

    def get(self, request):
        return _ok({"program": promotions.referral_settings()})

    def put(self, request):
        body = _body(request)
        try:
            reason = _reason(body)
            new = clean_referral(body.get("value"))
            before = promotions.referral_settings()
            with transaction.atomic():
                approval = None
                if new["enabled"] and not before["enabled"]:
                    approval = approvals.create_request(
                        user=request.user, action="pricing.promotion_activate",
                        payload={"model": "referral", "value": new},
                        summary=f"Switch on the referral program. {reason}", request=request)
                    new = {**new, "enabled": False}  # stays off until the approver decides
                row, _ = PricingSetting.objects.get_or_create(key="referral_program")
                row.value_json, row.updated_by = new, request.user
                row.save()
                _audited(request=request, action="pricing.referral.update", target="pricing_setting:referral_program",
                         result="allowed", status_code=200, reason=reason, before=before, after=new)
        except _Bad as e:
            return _bad(e)
        except approvals.ApprovalError as e:
            return _fail(str(e), e.code, status.HTTP_403_FORBIDDEN)
        except _AuditWriteFailed:
            return _audit_down()
        if approval:
            return _ok({"program": new, "approval_id": approval.pk, "status": "pending_approval"},
                       status.HTTP_202_ACCEPTED)
        return _ok({"program": new})

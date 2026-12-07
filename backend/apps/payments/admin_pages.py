"""
Django admin pages and services for the payments area (spec 07 requirements 3, 4, 5.5, 6; master spec 8, 9).

Everything here writes through the services the old pricing API used (price_schedule, approvals, services,
promotions). Nothing re-implements a pricing or refund rule:

* a price change is a new inactive PlanPrice version plus a `pricing.price_activate` approval (second approver),
* switching a coupon, promotion or the referral program on is a `pricing.promotion_activate` approval,
* a refund is a RefundRequest decided by a different staff member (services.approve_refund_request).

Pages (registered at import, served inside admin_view): transaction centre, finance overview, reconciliation,
student evidence download.
"""
from __future__ import annotations

import csv
import io
import os
import uuid as uuidlib
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Max, Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.utils import timezone
from django.utils.http import urlencode
from django.utils.translation import gettext as _

from apps.core import approvals
from apps.core.admin_gates import gated, table_probe
from apps.core.admin_upgrade import _role_ok, register_admin_view, register_page
from apps.core.audit import AuditWriteFailed, record_strict

from . import admin_pricing, analytics, catalogue_cache, services, student_evidence  # noqa: F401  (admin_pricing registers its approval actions)
from . import admin_promotions  # noqa: F401  (registers pricing.promotion_activate)
from .models import (SourceCode, FinancialAuditLog, Invoice, Order, Package, Payment, PaymentAttempt, Plan, PlanFeature,
                     PlanPrice, Refund, RefundRequest, StudentVerification)

PRICE_PERM = "pricing.manage"


# ── small helpers ─────────────────────────────────────────────────────────────

def money(minor, currency="EGP") -> str:
    """Minor units (piastres) as a readable amount."""
    try:
        return f"{Decimal(int(minor)) / 100:,.2f} {currency}"
    except (TypeError, ValueError):
        return "-"


def _ctx(request, title, **extra) -> dict:
    return {**admin.site.each_context(request), "title": title, **extra}


def _audit_page(request, action, target, reason="", before=None, after=None):
    record_strict(request=request, action=action, target=target, result="allowed", reason=(reason or "Django admin")[:500],
                  before=before, after=after)


# ── price versions (07-3.2, 07-3.4) ───────────────────────────────────────────

def propose_price(request, *, plan, interval, amount, currency="EGP", package=None, grandfather=True,
                  effective_at=None, reason=""):
    """A new price VERSION, inactive until a second person approves it. Same steps as the old pricing API."""
    with transaction.atomic():
        plan = Plan.objects.select_for_update().get(pk=plan.pk)
        if package is None:
            prev = plan.prices.filter(interval=interval).exclude(package=None).first()
            package = prev.package if prev else None
        latest = plan.prices.filter(interval=interval).aggregate(m=Max("version"))["m"] or 0
        extra = {"valid_from": effective_at} if effective_at else {}
        price = PlanPrice.objects.create(plan=plan, interval=interval, amount=amount, currency=currency,
                                         version=latest + 1, package=package, is_active=False,
                                         created_by=request.user, grandfather_existing=grandfather, **extra)
        _audit_page(request, "pricing.price.propose", f"plan:{plan.slug} {interval}", reason, None,
                    {"version": price.version, "amount": amount, "grandfather_existing": grandfather,
                     "effective_at": effective_at.isoformat() if effective_at else None})
        req = approvals.create_request(
            user=request.user, action="pricing.price_activate", payload={"price_id": price.pk},
            summary=(f"Price {plan.slug} {interval} v{price.version}: {amount} piastres"
                     f"{' from ' + effective_at.date().isoformat() if effective_at else ''}. {reason}"),
            request=request)
    return price, req


def _execute_package_price(req) -> dict:
    """What approving a package price change does: the SKU checkout sells takes the new price."""
    pkg = Package.objects.select_for_update().get(pk=req.payload["package_id"])
    Package.objects.filter(pk=pkg.pk).update(price_amount=int(req.payload["amount"]))
    catalogue_cache.invalidate()  # a queryset update sends no signal
    return {"package": pkg.slug, "amount": int(req.payload["amount"])}


approvals.register(approvals.ApprovalAction(
    key="pricing.package_price", request_permission=PRICE_PERM, approve_permission=PRICE_PERM,
    execute=_execute_package_price, risk="high"))


def request_package_price(request, package, amount: int, reason: str):
    return approvals.create_request(
        user=request.user, action="pricing.package_price", payload={"package_id": package.pk, "amount": int(amount)},
        summary=f"Package {package.slug} price to {amount} piastres. {reason}"[:300], request=request)


def request_activation(request, model: str, obj, reason: str = ""):
    """Switching a coupon or promotion ON is a mass promotion: a second approver decides (07-3.4)."""
    return approvals.create_request(
        user=request.user, action="pricing.promotion_activate", payload={"model": model, "uuid": str(obj.uuid)},
        summary=f"Switch on {model} {obj.code}. {reason or 'Requested in the admin'}"[:300], request=request)


# ── plans and packages: clone (07-3.1) ────────────────────────────────────────

def _free_slug(model, base: str, max_len: int) -> str:
    slug = f"{base}-copy"[:max_len]
    n = 2
    while model.objects.filter(slug=slug).exists():
        suffix = f"-copy-{n}"
        slug = f"{base[:max_len - len(suffix)]}{suffix}"
        n += 1
    return slug


def clone_plan(source: Plan) -> Plan:
    """A private copy of a plan with its feature matrix. No price is copied: the copy gets its own, approved, price."""
    with transaction.atomic():
        plan = Plan.objects.create(
            slug=_free_slug(Plan, source.slug, 80), name_en=f"{source.name_en} (copy)"[:120], name_ar=source.name_ar,
            audience=source.audience, is_public=False, is_custom=source.is_custom, company=source.company,
            sort=source.sort, admin_edited=True)
        PlanFeature.objects.bulk_create([PlanFeature(plan=plan, feature_id=pf.feature_id, value_json=pf.value_json)
                                         for pf in source.plan_features.all()])
    catalogue_cache.invalidate()
    return plan


def clone_package(source: Package) -> Package:
    """A copy that starts switched off, so nothing is sold until a person turns it on."""
    return Package.objects.create(
        name=f"{source.name} (copy)"[:120], slug=_free_slug(Package, source.slug, 140), description=source.description,
        audience=source.audience, platform_code=source.platform_code, price_amount=source.price_amount,
        currency=source.currency, interval=source.interval, entitlement_plan=source.entitlement_plan, is_active=False)


# ── coupon final-price preview (07-4.1) ───────────────────────────────────────

def coupon_preview(coupon) -> list[dict]:
    """For every package the coupon can apply to: list price, discount and the final price. Real rows, no writes."""
    packages = Package.objects.filter(is_active=True)
    if coupon.pk and coupon.packages.exists():
        packages = coupon.packages.all()
    if coupon.audience:
        packages = packages.filter(audience=coupon.audience)
    rows = []
    for pkg in packages.order_by("audience", "price_amount")[:50]:
        listed = int(pkg.price_amount)
        if coupon.min_amount and listed < coupon.min_amount:
            rows.append({"package": pkg.name, "list": money(listed, pkg.currency), "discount": "-",
                         "final": money(listed, pkg.currency), "note": _("Below the minimum amount")})
            continue
        cut = coupon.discount_for(listed)
        rows.append({"package": pkg.name, "list": money(listed, pkg.currency), "discount": money(cut, pkg.currency),
                     "final": money(listed - cut, pkg.currency),
                     "note": f"{round(cut * 100 / listed, 1)}%" if listed else ""})
    return rows


# ── pricing settings (admin copy of the old settings validation) ──────────────

SETTING_KEYS = ("ai_credit_weights", "vat", "max_discount_percent", "refund_approval", "referral_program")


def clean_setting(key: str, value) -> dict:
    """Validate one pricing setting. Raises ValueError with a message. Same rules as the old settings API."""
    if key not in SETTING_KEYS:
        raise ValueError(_("Unknown setting. Allowed: %(keys)s.") % {"keys": ", ".join(SETTING_KEYS)})
    if not isinstance(value, dict):
        raise ValueError(_("The value must be a JSON object."))
    if key == "ai_credit_weights":
        if not value or any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in value.values()):
            raise ValueError(_("Every weight is a whole number, 0 or more."))
        return value
    if key == "max_discount_percent":
        pct = value.get("percent")
        if isinstance(pct, bool) or not isinstance(pct, int) or not 0 <= pct <= 100:
            raise ValueError(_("percent is a whole number between 0 and 100."))
        return {"percent": pct}
    if key == "refund_approval":
        n = value.get("threshold_minor")
        if isinstance(n, bool) or not isinstance(n, int) or n < 0:
            raise ValueError(_("threshold_minor is a whole number of piastres, 0 or more."))
        return {"threshold_minor": n}
    try:
        if key == "referral_program":
            return admin_promotions.clean_referral(value)
        rate = value.get("rate_percent")
        if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not 0 <= rate <= 100:
            raise ValueError(_("rate_percent is between 0 and 100."))
        return admin_pricing._clean_vat(value)
    except admin_pricing._Bad as e:
        raise ValueError(e.message)


# ── transaction centre (07-6.1, master 9.4) ───────────────────────────────────

def resolve_references(q: str) -> list[str]:
    """Order or payment references that match `q`: an order, payment, attempt, gateway, invoice or refund id."""
    q = (q or "").strip()
    if not q:
        return []
    found: list[str] = []

    def add(ref):
        if ref and ref not in found:
            found.append(ref)

    add(Order.objects.filter(reference__iexact=q).values_list("reference", flat=True).first())
    for ref in Payment.objects.filter(Q(reference__iexact=q) | Q(provider_reference=q)).values_list("reference", flat=True)[:10]:
        add(ref)
    for ref in Invoice.objects.filter(reference__iexact=q).values_list("order__reference", flat=True)[:5]:
        add(ref)
    for ref in Refund.objects.filter(Q(reference__iexact=q) | Q(provider_reference=q) | Q(provider_refund_id=q)
                                     ).values_list("payment__reference", flat=True)[:5]:
        add(ref)
    for ref in RefundRequest.objects.filter(reference__iexact=q).values_list("payment__reference", flat=True)[:5]:
        add(ref)
    try:
        uid = uuidlib.UUID(q)
    except ValueError:
        uid = None
    if uid:
        for ref in PaymentAttempt.objects.filter(uuid=uid).values_list("payment__reference", flat=True)[:1]:
            add(ref)
        add(Payment.objects.filter(uuid=uid).values_list("reference", flat=True).first())
        add(Order.objects.filter(uuid=uid).values_list("reference", flat=True).first())
    return found


def _tx_summary(reference: str) -> dict | None:
    timeline = analytics.transaction_timeline(reference)
    if timeline is None:
        return None
    order = Order.objects.select_related("package", "coupon", "user", "company").get(reference=timeline["order"])
    payments = list(Payment.objects.filter(reference__in=timeline["payments"]).order_by("created_at"))
    rows = []
    for p in payments:
        refundable = services.refundable_amount(p) if p.status == Payment.Status.SUCCEEDED else 0
        rows.append({"p": p, "amount": money(p.amount, p.currency), "refundable": refundable,
                     "refundable_text": money(refundable, p.currency)})
    requests_ = RefundRequest.objects.filter(payment__in=payments).select_related("requested_by", "approved_by")
    for e in timeline["events"]:
        e["amount_text"] = money(e["amount"], e.get("currency") or "EGP") if e.get("amount") is not None else ""
    return {"timeline": timeline, "events": timeline["events"], "order": order, "payments": rows, "total": money(order.total, order.currency),
            "discount": money(order.discount, order.currency), "refund_requests": list(requests_),
            "threshold": money(services.refund_approval_threshold())}


def _parse_major(raw: str):
    """'12.50' -> 1250 piastres. Blank -> None (full refund). Raises ValueError."""
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        value = int((Decimal(raw) * 100).to_integral_value())
    except (InvalidOperation, ValueError):
        raise ValueError(_("The amount is not a number."))
    if value <= 0:
        raise ValueError(_("The amount must be above zero."))
    return value


def _tx_post(request):
    action = request.POST.get("action")
    back = f"{request.path}?{urlencode({'q': request.POST.get('q', '')})}"
    if not _role_ok(request, "finance.manage"):
        raise PermissionDenied
    try:
        if action == "request_refund":
            payment = Payment.objects.filter(reference=request.POST.get("payment_reference", "")).first()
            if payment is None:
                raise ValueError(_("Unknown payment."))
            with transaction.atomic():
                req = services.request_refund(requester=request.user, payment=payment,
                                              amount=_parse_major(request.POST.get("amount", "")),
                                              reason=(request.POST.get("reason") or "").strip())
                _audit_page(request, "finance.refund_request.create", f"refund_request:{req.reference}",
                            req.reason, None, {"amount": req.amount, "payment": payment.reference})
            messages.success(request, _("Refund request %(ref)s created. A different staff member must approve it.")
                             % {"ref": req.reference})
        elif action == "decide_refund":
            req = RefundRequest.objects.filter(reference=request.POST.get("reference", "")).first()
            if req is None:
                raise ValueError(_("Unknown refund request."))
            decide_refund_request(request, req, request.POST.get("decision"), request.POST.get("note", ""))
        else:
            raise ValueError(_("Unknown action."))
    except ValueError as e:
        messages.error(request, str(e))
    except AuditWriteFailed:
        messages.error(request, _("The audit row could not be written. Nothing was changed."))
    return redirect(back)


def decide_refund_request(request, req: RefundRequest, decision: str, note: str = ""):
    """Approve (runs the real refund) or reject. The service refuses an approver who is the requester."""
    if decision == "approve":
        services.approve_refund_request(refund_request=req, approver=request.user)
    elif decision == "reject":
        services.reject_refund_request(refund_request=req, approver=request.user, note=note)
    else:
        raise ValueError(_("Decision must be approve or reject."))
    _audit_page(request, f"finance.refund_request.{decision}", f"refund_request:{req.reference}", note)
    messages.success(request, _("Refund request %(ref)s: %(d)s.") % {"ref": req.reference, "d": decision})


def transaction_center(request):
    if request.method == "POST":
        return _tx_post(request)
    q = (request.GET.get("q") or "").strip()
    matches = resolve_references(q)
    detail = _tx_summary(matches[0]) if matches else None
    recent = []
    source = (request.GET.get("source") or "").strip().upper()[:10]
    if not q:
        recent_qs = Payment.objects.select_related("order", "order__package").order_by("-created_at")
        if source:
            recent_qs = recent_qs.filter(order__product_code=source)
        recent = list(recent_qs[:25])
    pending = RefundRequest.objects.filter(status=RefundRequest.Status.PENDING).select_related(
        "payment", "requested_by").order_by("created_at")[:25]
    ctx = _ctx(request, _("Transaction centre"), q=q, matches=matches, detail=detail, recent=recent,
               pending_requests=pending, searched=bool(q), can_manage=_role_ok(request, "finance.manage"),
               source=source, sources=SourceCode.objects.order_by("code"))
    return TemplateResponse(request, "admin/payments/transaction_center.html", ctx)


# ── finance overview (07-6.2) ─────────────────────────────────────────────────

def finance_overview(request):
    try:
        days = min(365, max(1, int(request.GET.get("days") or 30)))
    except ValueError:
        days = 30
    currency = request.GET.get("currency") or None
    if currency not in (None, "EGP", "USD"):
        currency = None
    since = timezone.now() - timedelta(days=days)
    m = analytics.finance_metrics(currency=currency, since=since)
    cur = currency or "EGP"
    top = max([s["count"] for s in m["funnel"]] or [0]) or 1
    funnel = [{**s, "width": round(100 * s["count"] / top)} for s in m["funnel"]]
    overview = analytics.financial_overview(currency=currency, since=since)
    ctx = _ctx(request, _("Finance overview"), m=m, days=days, currency=currency or "", funnel=funnel,
               gross=money(m["revenue"]["gross"], cur), refunded=money(m["revenue"]["refunded"], cur),
               net=money(m["revenue"]["net"], cur), coupon_cost=money(m["revenue"]["coupon_cost"], cur),
               mrr=money(m["mrr"]["amount"], cur), arpu=money(m["arpu"], cur), overview=overview,
               by_package=[{**r, "total_text": money(r["total"], cur)} for r in overview["revenue_by_package"]],
               by_platform=[{**r, "total_text": money(r["total"], cur)} for r in overview["revenue_by_platform"]],
               pending_refunds=RefundRequest.objects.filter(status="pending").count(),
               windows=(7, 30, 90, 365))
    return TemplateResponse(request, "admin/payments/finance_overview.html", ctx)


# ── reconciliation (07-5.5) ───────────────────────────────────────────────────

def reconciliation_page(request):
    from apps.core import flags

    from .reconciliation import RECONCILIATION_FLAG

    verify = request.GET.get("provider_verify") == "1"
    data = analytics.reconcile(provider_verify=verify)
    if request.GET.get("export") == "csv":
        if not (_role_ok(request, "finance.manage") and _role_ok(request, "exports.run")):
            raise PermissionDenied
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(analytics.EXPORT_COLUMNS)
        for e in data["all_exceptions"]:
            writer.writerow([e.get(c, "") for c in analytics.EXPORT_COLUMNS])
        with transaction.atomic():
            FinancialAuditLog.objects.create(actor=request.user, action="reconciliation.exported",
                                             entity_type="Reconciliation", entity_ref=timezone.now().date().isoformat(),
                                             after={"rows": len(data["all_exceptions"]), "counts": data["counts"]})
            _audit_page(request, "admin.export", "payments.Reconciliation", "reconciliation export")
        resp = HttpResponse(buf.getvalue(), content_type="text/csv")
        resp["Content-Disposition"] = 'attachment; filename="usam-reconciliation.csv"'
        return resp
    FinancialAuditLog.objects.create(actor=request.user, action="reconciliation.viewed", entity_type="Reconciliation",
                                     entity_ref=timezone.now().date().isoformat(),
                                     after={"exceptions": data["exception_count"], "counts": data["counts"]})
    ctx = _ctx(request, _("Reconciliation"), data=data, verify=verify,
               daily_job_on=flags.is_enabled(RECONCILIATION_FLAG, default=False),
               can_export=_role_ok(request, "finance.manage") and _role_ok(request, "exports.run"),
               counts=sorted(data["counts"].items()))
    return TemplateResponse(request, "admin/payments/reconciliation.html", ctx)


# ── student evidence (audited download) ───────────────────────────────────────

def student_evidence_download(request, uuid):
    v = StudentVerification.objects.filter(uuid=uuid).first()
    path = student_evidence.path_for(v.evidence_ref) if v else None
    if path is None:
        raise Http404
    with transaction.atomic():
        _audit_page(request, "pricing.student.evidence_download", f"student:{v.user_id}", "", None,
                    {"verification": str(v.uuid)})
    name = os.path.basename(path)
    resp = FileResponse(open(path, "rb"), content_type=student_evidence.content_type(name))
    resp["Content-Disposition"] = f'attachment; filename="evidence-{v.uuid}.{name.rsplit(".", 1)[-1]}"'
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Cache-Control"] = "private, no-store"
    return resp


# ── registration ──────────────────────────────────────────────────────────────
# Gate (spec 01 req 1.2): no flag in the old registry (payments stay stubbed); probe = payment tables answer.
register_admin_view, register_page = gated(register_admin_view, register_page,
                                           probe=table_probe("payments.Payment", "payments.Order", "payments.Plan"))
register_admin_view("payments/transactions/", transaction_center, name="payments_transactions",
                    permission="finance.view")
register_admin_view("payments/finance/", finance_overview, name="payments_finance", permission="finance.view")
register_admin_view("payments/reconciliation/", reconciliation_page, name="payments_reconciliation",
                    permission="finance.view")
register_admin_view("payments/student-evidence/<uuid:uuid>/", student_evidence_download,
                    name="payments_student_evidence", permission=PRICE_PERM)

register_page("payments", title_en="Finance overview", title_ar="النظرة المالية", icon="monitoring",
              url_name="admin:payments_finance", permission="finance.view")
register_page("payments", title_en="Transaction centre", title_ar="مركز المعاملات", icon="receipt_long",
              url_name="admin:payments_transactions", permission="finance.view")
register_page("payments", title_en="Reconciliation", title_ar="المطابقة المالية", icon="rule",
              url_name="admin:payments_reconciliation", permission="finance.view")

"""Admin control plane, payments part 2: source codes, payment funnel, disputes, dunning queue,
entitlement-source view and voucher assignment (master spec 8.2, 8.3, 9.2 to 9.5).

Pages (all inside /admin/, sign-in and MFA come from admin_view):
  payments/source-codes/        the admin-managed list of order source codes          (pricing.manage)
  payments/funnel/              the payment funnel, stage by stage                    (finance.view)
  payments/dispute-new/         enter a dispute by hand                               (finance.manage)
  payments/dispute-detail/<ref>/ one dispute: evidence, won, ask for lost or accepted  (finance.view, actions finance.manage)
  payments/dunning/             the failed-renewal queue                              (finance.view)
  payments/entitlement-source/  which source gave each feature its value, per user    (finance.view)
  payments/voucher-assign/      give a generated coupon code to a user or a company   (pricing.manage)
"""
from __future__ import annotations

import re
import uuid as uuidlib
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.html import format_html
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from unfold.admin import ModelAdmin
from unfold.contrib.filters.admin import ChoicesDropdownFilter, RangeDateFilter
from unfold.decorators import display

from apps.core import approvals, flags
from apps.core.admin_upgrade import _role_ok, register_admin_view, register_page
from apps.core.audit import AuditWriteFailed, record_strict
from apps.core.models import ApprovalRequest

from . import disputes, dunning, entitlement_source, payment_funnel
from .admin_pages import money
from .models import (Coupon, CouponAssignment, CouponRedemption, Dispute, DunningAttempt, FinancialAuditLog, Order,
                     Payment, PaymentMethodToken, SourceCode)

VIEW, MANAGE, PRICE = "finance.view", "finance.manage", "pricing.manage"
CODE_RE = re.compile(r"^[A-Z][A-Z0-9]{0,9}$")


def _ctx(request, title, **extra) -> dict:
    return {**admin.site.each_context(request), "title": title, **extra}


def _audit(request, action, target, reason="", before=None, after=None):
    record_strict(request=request, action=action, target=target, result="allowed",
                  reason=(reason or "Django admin")[:500], before=before, after=after)


def _need(request, code):
    if not _role_ok(request, code):
        raise PermissionDenied


# ── source codes (9.2) ────────────────────────────────────────────────────────

def source_codes(request):
    _need(request, PRICE)
    if request.method == "POST":
        try:
            with transaction.atomic():
                if request.POST.get("action") == "add":
                    code = (request.POST.get("code") or "").strip().upper()
                    label = (request.POST.get("label") or "").strip()[:80]
                    if not CODE_RE.match(code):
                        raise ValueError(_("A code is 1 to 10 capital letters or digits, starting with a letter."))
                    if not label:
                        raise ValueError(_("A name is required."))
                    if SourceCode.objects.filter(code=code).exists():
                        raise ValueError(_("This code already exists."))
                    SourceCode.objects.create(code=code, label=label)
                    _audit(request, "pricing.source_code.add", f"source_code:{code}", label, None, {"label": label})
                    messages.success(request, _("Source code %(c)s added.") % {"c": code})
                elif request.POST.get("action") == "toggle":
                    sc = SourceCode.objects.select_for_update().filter(uuid=request.POST.get("uuid") or None).first()
                    if sc is None:
                        raise ValueError(_("Unknown source code."))
                    sc.is_active = not sc.is_active
                    sc.save(update_fields=["is_active", "updated_at"])
                    _audit(request, "pricing.source_code.toggle", f"source_code:{sc.code}", "", None,
                           {"is_active": sc.is_active})
                    messages.success(request, _("Source code %(c)s updated.") % {"c": sc.code})
        except ValueError as e:
            messages.error(request, str(e))
        except AuditWriteFailed:
            messages.error(request, _("The audit log is not available, so nothing was changed."))
        return redirect(reverse("admin:payments_source_codes"))
    used = {r["product_code"]: r["n"] for r in Order.objects.exclude(product_code="")
            .values("product_code").annotate(n=Count("pk"))}
    out = [{"sc": sc, "orders": used.get(sc.code, 0)} for sc in SourceCode.objects.order_by("code")]
    return TemplateResponse(request, "admin/payments/source_codes.html",
                            _ctx(request, _("Order source codes"), rows=out))


# ── funnel (9.3) ──────────────────────────────────────────────────────────────

def funnel_page(request):
    _need(request, VIEW)
    try:
        days = min(365, max(1, int(request.GET.get("days") or 30)))
    except ValueError:
        days = 30
    currency = request.GET.get("currency") or None
    if currency not in (None, "EGP", "USD"):
        currency = None
    source = (request.GET.get("source") or "").strip().upper()[:10] or None
    since = timezone.now() - timedelta(days=days)
    stages = payment_funnel.with_percent(payment_funnel.funnel_stages(since=since, currency=currency,
                                                                      product_code=source))
    return TemplateResponse(request, "admin/payments/funnel.html", _ctx(
        request, _("Payment funnel"), stages=stages, missing=payment_funnel.not_tracked(stages), days=days,
        currency=currency or "", source=source or "", windows=(7, 30, 90, 365),
        sources=SourceCode.objects.order_by("code"),
        by_source=payment_funnel.by_source(since=since, currency=currency)))


# ── disputes (9.4, 9.5) ───────────────────────────────────────────────────────

def _parse_major(raw: str) -> int:
    try:
        value = int((Decimal((raw or "").strip()) * 100).to_integral_value())
    except (InvalidOperation, ValueError):
        raise ValueError(_("The amount is not a number."))
    if value <= 0:
        raise ValueError(_("The amount must be above zero."))
    return value


def dispute_new(request):
    _need(request, MANAGE)
    values = {k: request.POST.get(k, "") for k in ("payment", "reason", "amount", "gateway_reference", "respond_by",
                                                   "notes")}
    if request.method == "POST":
        try:
            payment = Payment.objects.filter(reference=values["payment"].strip()).first()
            if payment is None:
                raise ValueError(_("Unknown payment reference."))
            respond_by = None
            if values["respond_by"].strip():
                respond_by = parse_datetime(values["respond_by"].strip().replace(" ", "T"))
                if respond_by is None:
                    raise ValueError(_("The deadline is not a date and time (YYYY-MM-DD HH:MM)."))
                if timezone.is_naive(respond_by):
                    respond_by = timezone.make_aware(respond_by)
            with transaction.atomic():
                d = disputes.open_dispute(payment=payment, reason=values["reason"],
                                          amount=_parse_major(values["amount"]),
                                          gateway_reference=values["gateway_reference"], respond_by=respond_by,
                                          notes=values["notes"], actor=request.user)
                _audit(request, "finance.dispute.open", f"dispute:{d.reference}", d.reason, None,
                       {"payment": payment.reference, "amount": d.amount})
            messages.success(request, _("Dispute %(r)s recorded.") % {"r": d.reference})
            return redirect(reverse("admin:payments_dispute_page", args=[d.reference]))
        except (ValueError, disputes.DisputeError) as e:
            messages.error(request, str(e))
        except AuditWriteFailed:
            messages.error(request, _("The audit log is not available, so nothing was changed."))
    return TemplateResponse(request, "admin/payments/dispute_new.html",
                            _ctx(request, _("Record a dispute"), values=values))


def dispute_page(request, ref):
    _need(request, VIEW)
    d = Dispute.objects.select_related("payment", "payment__order", "created_by").filter(reference=ref).first()
    if d is None:
        from django.http import Http404

        raise Http404
    if request.method == "POST":
        _need(request, MANAGE)
        action = request.POST.get("action")
        note = (request.POST.get("note") or "").strip()
        try:
            with transaction.atomic():
                if action == "evidence":
                    disputes.send_evidence(d, note, actor=request.user)
                    _audit(request, "finance.dispute.evidence", f"dispute:{d.reference}", note[:200])
                    messages.success(request, _("Evidence saved."))
                elif action == "won":
                    disputes.mark_won(d, actor=request.user)
                    _audit(request, "finance.dispute.won", f"dispute:{d.reference}", note[:200])
                    messages.success(request, _("Marked as won."))
                elif action in disputes.MONEY_OUTCOMES:
                    req = disputes.request_money_outcome(request=request, d=d, outcome=action, note=note)
                    messages.success(request, _("Approval request #%(id)s created. A different approver decides it.")
                                     % {"id": req.pk})
                else:
                    raise ValueError(_("Unknown action."))
        except (ValueError, disputes.DisputeError, approvals.ApprovalError) as e:
            messages.error(request, str(e))
        except AuditWriteFailed:
            messages.error(request, _("The audit log is not available, so nothing was changed."))
        return redirect(reverse("admin:payments_dispute_page", args=[ref]))
    pending = [r for r in ApprovalRequest.objects.filter(action="finance.dispute_resolve", status="pending")
               if (r.payload or {}).get("dispute") == d.reference]
    return TemplateResponse(request, "admin/payments/dispute.html", _ctx(
        request, _("Dispute %(r)s") % {"r": d.reference}, d=d, amount=money(d.amount, d.currency),
        closed=d.status in disputes.CLOSED, pending=pending, can_manage=_role_ok(request, MANAGE),
        overdue=bool(d.respond_by and d.respond_by < timezone.now() and d.status not in disputes.CLOSED)))


@admin.register(Dispute)
class DisputeAdmin(ModelAdmin):
    """Read-mostly: rows are created on the Record a dispute page and changed on the dispute page."""

    list_display = ("reference", "payment", "amount", "currency", "status_badge", "reason", "respond_by", "page")
    list_filter = (("status", ChoicesDropdownFilter), "source", "currency", ("created_at", RangeDateFilter))
    search_fields = ("reference", "gateway_reference", "payment__reference", "reason")
    list_select_related = ("payment",)
    date_hierarchy = "created_at"

    @display(description=gettext_lazy("Status"), label={"open": "warning", "evidence_sent": "info", "won": "success",
                                                         "lost": "danger", "accepted": "danger"})
    def status_badge(self, obj):
        return obj.status

    @display(description=gettext_lazy("Open"))
    def page(self, obj):
        return format_html('<a href="{}">{}</a>', reverse("admin:payments_dispute_page", args=[obj.reference]),
                           _("Open"))


# ── dunning queue (9.5) ───────────────────────────────────────────────────────

def dunning_queue(request):
    _need(request, VIEW)
    state = request.GET.get("state") or ""
    qs = DunningAttempt.objects.select_related("subscription", "subscription__plan", "charge_order").order_by("due_at")
    if state in DunningAttempt.State.values:
        qs = qs.filter(state=state)
    rows = list(qs[:200])
    for a in rows:
        a.owner = a.subscription.subject_type + ":" + a.subscription.subject_id
    return TemplateResponse(request, "admin/payments/dunning.html", _ctx(
        request, _("Failed renewals (dunning)"), rows=rows, state=state, states=DunningAttempt.State.choices,
        flag_on=flags.is_enabled(dunning.FLAG, default=False), days=dunning.schedule_days(),
        counts={s: DunningAttempt.objects.filter(state=s).count() for s in DunningAttempt.State.values}))


@admin.register(DunningAttempt)
class DunningAttemptAdmin(ModelAdmin):
    list_display = ("subscription", "step", "due_at", "state", "sent_at", "charge_result", "note")
    list_filter = (("state", ChoicesDropdownFilter), "charge_result",
                   ("due_at", RangeDateFilter))
    search_fields = ("subscription__subject_id", "note")
    list_select_related = ("subscription",)


@admin.register(PaymentMethodToken)
class PaymentMethodTokenAdmin(ModelAdmin):
    """Saved payment methods. Read-only: the token reference is encrypted and never shown. The only action is revoke."""

    list_display = ("user", "company", "provider", "brand", "last4", "expiry_month", "expiry_year", "created_at",
                    "revoked_at")
    list_filter = ("provider", ("created_at", RangeDateFilter))
    search_fields = ("user__email", "last4")
    list_select_related = ("user", "company")
    actions = ["revoke_tokens"]

    @admin.action(description=gettext_lazy("Revoke the selected saved payment methods"))
    def revoke_tokens(self, request, queryset):
        _need(request, MANAGE)
        done = queryset.filter(revoked_at__isnull=True).update(revoked_at=timezone.now(), revoked_by=request.user,
                                                                updated_at=timezone.now())
        messages.success(request, _("%(n)s saved payment method(s) revoked. They will not be charged again.")
                         % {"n": done})


# ── entitlement source (8.2) ──────────────────────────────────────────────────

def _is_uuid(v: str) -> bool:
    try:
        uuidlib.UUID(v)
        return True
    except ValueError:
        return False


def entitlement_source_page(request):
    _need(request, VIEW)
    q = (request.GET.get("q") or "").strip()
    company = (request.GET.get("company") or "").strip()
    obj, kind = _assignee(q, company)
    data = entitlement_source.sources_for(obj) if obj is not None else None
    return TemplateResponse(request, "admin/payments/entitlement_source.html", _ctx(
        request, _("Entitlement sources"), q=q, company=company, searched=bool(q or company), obj=obj, kind=kind,
        data=data, matrix_url=reverse("admin:payments_matrix") if _url_ok("admin:payments_matrix") else ""))


def _url_ok(name) -> bool:
    try:
        reverse(name)
        return True
    except Exception:  # noqa: BLE001
        return False


# ── voucher assignment (8.3) ──────────────────────────────────────────────────

def _assignee(q: str, company: str):
    from django.contrib.auth import get_user_model

    from apps.jobs.models import Company

    if company:
        cond = Q(pk=int(company)) if company.isdigit() else Q(uuid=company) if _is_uuid(company) else Q(pk=None)
        return Company.objects.filter(cond).first(), "company"
    if q:
        User = get_user_model()
        return (User.objects.filter(pk=int(q)).first() if q.isdigit()
                else User.objects.filter(email__iexact=q).first()), "user"
    return None, ""


def assign_voucher(coupon: Coupon, *, assignee, kind: str, reason: str, by) -> CouponAssignment:
    """Reserve one coupon code for one user or company. The code must be unused and not assigned already."""
    reason = (reason or "").strip()
    if not reason:
        raise ValueError(_("A reason is required."))
    if assignee is None:
        raise ValueError(_("Choose a user (email or id) or a company (id)."))
    with transaction.atomic():
        locked = Coupon.objects.select_for_update().get(pk=coupon.pk)
        if locked.times_redeemed or CouponRedemption.objects.filter(coupon=locked).exists():
            raise ValueError(_("This code was already used."))
        if locked.assignments.filter(revoked_at__isnull=True).exists():
            raise ValueError(_("This code is already assigned."))
        return CouponAssignment.objects.create(
            coupon=locked, user=assignee if kind == "user" else None, company=assignee if kind == "company" else None,
            reason=reason[:300], assigned_by=by)


def assignment_state(a: CouponAssignment) -> str:
    if a.revoked_at:
        return "revoked"
    redeemed = CouponRedemption.objects.filter(coupon=a.coupon)
    redeemed = redeemed.filter(user=a.user) if a.user_id else redeemed.filter(order__company=a.company)
    return "applied" if redeemed.exists() else "assigned"


def voucher_assign(request):
    _need(request, PRICE)
    if request.method == "POST":
        try:
            with transaction.atomic():
                if request.POST.get("action") == "revoke":
                    a = CouponAssignment.objects.select_for_update().filter(uuid=request.POST.get("uuid") or None).first()
                    if a is None or a.revoked_at:
                        raise ValueError(_("Unknown or already revoked assignment."))
                    a.revoked_at = timezone.now()
                    a.save(update_fields=["revoked_at", "updated_at"])
                    _audit(request, "pricing.voucher.revoke", f"coupon:{a.coupon.code}",
                           (request.POST.get("reason") or "")[:200])
                    messages.success(request, _("Assignment revoked."))
                else:
                    batch = (request.POST.get("batch") or "").strip()
                    code = (request.POST.get("code") or "").strip()
                    coupon = None
                    if code:
                        coupon = Coupon.objects.filter(code__iexact=code).first()
                    elif batch:
                        coupon = _next_free(batch)
                    if coupon is None:
                        raise ValueError(_("No free code found. Give a code, or a batch that still has free codes."))
                    assignee, kind = _assignee((request.POST.get("user") or "").strip(),
                                               (request.POST.get("company") or "").strip())
                    a = assign_voucher(coupon, assignee=assignee, kind=kind, reason=request.POST.get("reason", ""),
                                       by=request.user)
                    _audit(request, "pricing.voucher.assign", f"coupon:{coupon.code}", a.reason, None,
                           {"to": f"{kind}:{assignee.pk}", "batch": coupon.batch})
                    messages.success(request, _("Code %(c)s assigned.") % {"c": coupon.code})
        except ValueError as e:
            messages.error(request, str(e))
        except AuditWriteFailed:
            messages.error(request, _("The audit log is not available, so nothing was changed."))
        return redirect(reverse("admin:payments_voucher_assign"))
    rows = [{"a": a, "state": assignment_state(a)}
            for a in CouponAssignment.objects.select_related("coupon", "user", "company", "assigned_by")[:100]]
    batches = (Coupon.objects.exclude(batch="").order_by("-batch").values_list("batch", flat=True).distinct()[:50])
    return TemplateResponse(request, "admin/payments/voucher_assign.html", _ctx(
        request, _("Assign voucher codes"), rows=rows, batches=list(batches), values=request.GET))


def _next_free(batch: str):
    """The first code of the batch that is unused and not assigned."""
    taken = set(CouponAssignment.objects.filter(revoked_at__isnull=True).values_list("coupon_id", flat=True))
    taken |= set(CouponRedemption.objects.filter(coupon__batch=batch).values_list("coupon_id", flat=True))
    return Coupon.objects.filter(batch=batch, times_redeemed=0).exclude(pk__in=taken).order_by("code").first()


@admin.register(CouponAssignment)
class CouponAssignmentAdmin(ModelAdmin):
    list_display = ("coupon", "user", "company", "reason", "assigned_by", "revoked_at", "created_at")
    list_filter = (("created_at", RangeDateFilter),)
    search_fields = ("coupon__code", "user__email", "reason")
    list_select_related = ("coupon", "user", "company", "assigned_by")


@admin.register(SourceCode)
class SourceCodeAdmin(ModelAdmin):
    """Read-only list; adding and switching codes is done on the source codes page (audited, pricing.manage)."""

    list_display = ("code", "label", "is_active")
    search_fields = ("code", "label")


register_admin_view("payments/source-codes/", source_codes, name="payments_source_codes", permission=PRICE)
register_admin_view("payments/funnel/", funnel_page, name="payments_funnel", permission=VIEW)
register_admin_view("payments/dispute-new/", dispute_new, name="payments_dispute_new", permission=MANAGE)
register_admin_view("payments/dispute-detail/<str:ref>/", dispute_page, name="payments_dispute_page", permission=VIEW)
register_admin_view("payments/dunning/", dunning_queue, name="payments_dunning", permission=VIEW)
register_admin_view("payments/entitlement-source/", entitlement_source_page, name="payments_entitlement_source",
                    permission=VIEW)
register_admin_view("payments/voucher-assign/", voucher_assign, name="payments_voucher_assign", permission=PRICE)

register_page("payments", title_en="Payment funnel", title_ar="مسار الدفع", icon="filter_alt",
              url_name="admin:payments_funnel", permission=VIEW)
register_page("payments", title_en="Record a dispute", title_ar="تسجيل نزاع", icon="gavel",
              url_name="admin:payments_dispute_new", permission=MANAGE)
register_page("payments", title_en="Failed renewals", title_ar="التجديدات الفاشلة", icon="event_repeat",
              url_name="admin:payments_dunning", permission=VIEW)
register_page("payments", title_en="Entitlement sources", title_ar="مصادر الاستحقاقات", icon="key",
              url_name="admin:payments_entitlement_source", permission=VIEW)
register_page("payments", title_en="Assign voucher codes", title_ar="تعيين رموز القسائم", icon="redeem",
              url_name="admin:payments_voucher_assign", permission=PRICE)
register_page("payments", title_en="Order source codes", title_ar="رموز مصدر الطلب", icon="label",
              url_name="admin:payments_source_codes", permission=PRICE)

"""
Payments API (directive Part XXXVIII — frontend never touches financial state
directly; it goes through this service layer).

Endpoints:
  GET  /api/v1/payments/packages/                 list active packages
  POST /api/v1/payments/checkout/                 create order + provider checkout
  GET  /api/v1/payments/orders/<ref>/             order status (owner only)
  GET  /api/v1/payments/transactions/             current user's financial history
  POST /api/v1/payments/webhooks/<provider>/      provider webhook receiver
"""
from __future__ import annotations

from django.utils import timezone
from rest_framework import generics, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated, AllowAny
from apps.core.flags import FeatureEnabled
from rest_framework.exceptions import APIException
from rest_framework.permissions import BasePermission


class PaymentsDisabled(APIException):
    """503 with a stable code, so a client can show why paying is unavailable instead of a generic error."""

    status_code = 503
    default_code = "payments_disabled"
    default_detail = "Payments are not switched on."
    # The API error handler (apps/core/exceptions.py) puts this in `errors`.
    errors_payload = {"code": "payments_disabled"}


class PaymentsEnabled(BasePermission):
    """Payments stay off until PAYMENTS_ENABLED is true in the server environment (go-live rule).

    Answers 503 `payments_disabled` (never a success body) and runs before the per-feature switch.
    """

    def has_permission(self, request, view):
        from django.conf import settings

        if not getattr(settings, "PAYMENTS_ENABLED", False):
            raise PaymentsDisabled()
        # Test mode for staff only: while PAYMENTS_TEST_USERS (comma-separated emails) is not empty, only those
        # accounts may start a checkout. Empty (the default) changes nothing. Same 503 answer as "off".
        allow = getattr(settings, "PAYMENTS_TEST_USERS", None) or []
        if allow:
            email = str(getattr(request.user, "email", "") or "").strip().lower()
            if email not in {str(e).strip().lower() for e in allow}:
                raise PaymentsDisabled()
        return True
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Package, Order, Payment, PricingSetting, WebhookEvent
from . import funnel, promotions, services, webhook_events
from .providers import get_provider, ProviderError
from .providers.base import blocked_reason
from .serializers import PackageSerializer, OrderSerializer
import logging

logger = logging.getLogger(__name__)


def _report_failed_coupon(request, code: str) -> None:
    """Feed the security summary with a refused coupon. Only a hint is passed on (first 2 characters and the
    length), never the code. The monitoring module comes with PR 143; before that this does nothing."""
    try:
        from apps.monitoring.security_summary import record_failed_coupon
    except ImportError:
        return
    try:
        record_failed_coupon(request=request, user=request.user, code_hint=f"{code[:2]}…({len(code)})")
    except Exception:  # noqa: BLE001 - monitoring must never change the checkout answer
        logger.warning("views._report_failed_coupon: suppressed error", exc_info=True)


class PackageListView(generics.ListAPIView):
    serializer_class = PackageSerializer
    permission_classes = [AllowAny]

    def get_queryset(self):
        qs = Package.objects.filter(is_active=True)
        # Add-ons are bought from their own place, never from the plan grid, even when active.
        # P02 marks one with an AddonSpec row (reverse name `addon_spec`); the PricingSetting `addons` map
        # does the same for slugs defined there.
        if any(f.name == "addon_spec" for f in Package._meta.get_fields()):
            qs = qs.filter(addon_spec__isnull=True)
        row = PricingSetting.objects.filter(key="addons").first()
        if row and isinstance(row.value_json, dict) and row.value_json:
            qs = qs.exclude(slug__in=list(row.value_json))
        audience = self.request.query_params.get("audience")
        if audience:
            qs = qs.filter(audience=audience)
        return qs


class CheckoutView(APIView):
    """Create an order for a package and start a provider checkout session."""
    permission_classes = [IsAuthenticated, PaymentsEnabled, FeatureEnabled("checkout", default=False)]

    def post(self, request):
        package_slug = request.data.get("package")
        provider_name = (request.data.get("provider") or "stripe").lower()
        # alexbank is the MPGS hosted-checkout path (session + return + notification), not the generic adapter.
        reason = "" if provider_name == "alexbank" else blocked_reason(provider_name)
        if reason:  # refuse before any order or payment row exists
            return Response({"success": False, "message": "This payment provider is not available.",
                             "errors": {"code": "provider_blocked", "reason": reason}},
                            status=status.HTTP_400_BAD_REQUEST)
        pkg = Package.objects.filter(slug=package_slug, is_active=True).first()
        if not pkg:
            return Response({"success": False, "message": "Unknown package"},
                            status=status.HTTP_404_NOT_FOUND)

        # Employer packages bill the company (owner or admin only); individual packages bill the user.
        company = None
        if pkg.audience == Package.Audience.EMPLOYER:
            from .billing_access import BILLING_ROLES, company_and_role

            member_of, role = company_and_role(request.user)
            if member_of is not None and role not in BILLING_ROLES:
                return Response({"success": False, "message": "Only a company owner or admin can buy for the company.",
                                 "errors": {"code": "company_billing_required"}},
                                status=status.HTTP_403_FORBIDDEN)
            company = member_of  # None for a user with no company: billed to the user, as before
        coupon_code = str(request.data.get("coupon") or "").strip()
        # Source attribution (master spec 9.2): body "source", query ?src=, or the session value set on landing.
        session = getattr(request, "session", None)
        source = (request.data.get("source") or request.query_params.get("src")
                  or (session.get("checkout_source") if session is not None else "") or "")
        if promotions.enabled(request.user):
            try:
                order = promotions.create_order(user=request.user, package=pkg, company=company,
                                                coupon_code=coupon_code, product_code=source)
            except promotions.PromotionError as e:
                if coupon_code:
                    _report_failed_coupon(request, coupon_code)
                return Response({"success": False, "message": "Coupon not accepted.",
                                 "errors": {"code": "coupon_refused", "reason": e.reason}},
                                status=status.HTTP_400_BAD_REQUEST)
        elif coupon_code:  # never charge full price silently when a code was typed
            _report_failed_coupon(request, coupon_code)
            return Response({"success": False, "message": "Coupons are not switched on.",
                             "errors": {"code": "coupon_refused", "reason": "promotions_disabled"}},
                            status=status.HTTP_400_BAD_REQUEST)
        else:
            order = services.create_order(user=request.user, package=pkg, company=company, product_code=source)
        if provider_name == "alexbank" and order.total > 0:
            from .mpgs_views import start_session

            order.status = Order.Status.PENDING
            order.save(update_fields=["status", "updated_at"])
            funnel.checkout_started(order, provider=provider_name)
            resp = start_session(request.user, order.reference)
            if resp.status_code == 200:
                resp.data["data"].update({"provider": "alexbank", "checkout_url": ""})
            return resp
        payment = Payment.objects.create(
            order=order, amount=order.total, currency=order.currency,
            provider=provider_name, status=Payment.Status.PENDING,
            platform_code=order.platform_code,
        )
        order.status = Order.Status.PENDING
        order.save(update_fields=["status", "updated_at"])
        funnel.checkout_started(order, provider=provider_name)

        # Free orders (total 0) are fulfilled immediately without a provider.
        if order.total == 0:
            services.mark_order_paid(order=order, payment=payment, actor=request.user)
            return Response({"success": True, "data": {"order": order.reference, "checkout_url": ""}})

        try:
            provider = get_provider(provider_name)
            result = provider.create_payment(
                amount=order.total, currency=order.currency, reference=order.reference,
                metadata={"order": order.reference, "user_id": str(request.user.id)},
            )
        except ProviderError as e:
            payment.status = Payment.Status.FAILED
            payment.save(update_fields=["status", "updated_at"])
            return Response({"success": False, "message": str(e)},
                            status=status.HTTP_502_BAD_GATEWAY)

        payment.provider_reference = result.provider_reference
        payment.status = Payment.Status.PROCESSING
        payment.save(update_fields=["provider_reference", "status", "updated_at"])

        return Response({"success": True, "data": {
            "order": order.reference,
            "checkout_url": result.checkout_url,
            "provider_reference": result.provider_reference,
        }})


class CheckoutAvailableView(APIView):
    """GET: may THIS user start a card payment now? True only when PAYMENTS_ENABLED, the `checkout` switch and the
    test-users gate (PAYMENTS_TEST_USERS) all allow it. The upgrade button shows only on true."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from apps.core import flags

        try:
            PaymentsEnabled().has_permission(request, self)
            ok = bool(flags.is_enabled("checkout", default=False))
        except PaymentsDisabled:
            ok = False
        return Response({"success": True, "data": {"available": ok}})


class AddonPurchaseView(APIView):
    """Create the order for an add-on. The buyer then pays it through POST /payments/mpgs/session/;
    the entitlement is added only after the gateway confirms the payment (mpgs_confirm)."""
    permission_classes = [IsAuthenticated, PaymentsEnabled, FeatureEnabled("addon_checkout", default=False)]

    def post(self, request):
        from . import addons

        try:
            order = addons.create_addon_order(user=request.user, package_slug=str(request.data.get("addon") or ""))
        except addons.AddonError as e:
            code = 404 if e.code == "unknown_addon" else 400
            return Response({"success": False, "message": "Add-on not available.",
                             "errors": {"code": e.code}}, status=code)
        order.status = Order.Status.PENDING
        order.save(update_fields=["status", "updated_at"])
        funnel.checkout_started(order, kind="addon")
        return Response({"success": True, "data": {"order": order.reference, "amount": order.total,
                                                    "currency": order.currency}},
                        status=status.HTTP_201_CREATED)


def _subscription_subject(request):
    """('user'|'company', id) the caller may manage, or a refusal Response."""
    scope = request.query_params.get("scope") or (request.data.get("scope") if hasattr(request.data, "get") else "")
    if scope == "company":
        from .billing_access import billing_company

        company = billing_company(request.user)
        if company is None:
            return Response({"success": False, "message": "Only a company owner or admin can manage the company plan.",
                             "errors": {"code": "company_billing_required"}}, status=status.HTTP_403_FORBIDDEN)
        return ("company", str(company.pk))
    return ("user", str(request.user.pk))


def _live_subscription(subject):
    from .models import Subscription

    return (Subscription.objects.filter(subject_type=subject[0], subject_id=subject[1],
                                        status__in=[Subscription.Status.ACTIVE, Subscription.Status.TRIAL,
                                                    Subscription.Status.PAST_DUE],
                                        current_period_end__isnull=False, current_period_end__gt=timezone.now())
            .select_related("plan").order_by("-current_period_start").first())


def _subscription_data(sub) -> dict:
    return {"uuid": str(sub.uuid), "plan": sub.plan.slug, "plan_name_en": sub.plan.name_en,
            "plan_name_ar": sub.plan.name_ar, "status": sub.status,
            "current_period_end": sub.current_period_end, "cancel_at_period_end": sub.cancel_at_period_end}


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def subscription_cancel_at_period_end(request):
    """GET the caller's live subscription; POST {cancel: true|false, scope?: "company"} to cancel at period end or
    undo it. Access continues until `current_period_end`; nothing is refunded and no money moves.

    Personal plans: the user themselves. Company plans (scope=company): the company's owner or admin only.
    Idempotent: asking for the state it already has changes nothing and writes no audit row.
    """
    subject = _subscription_subject(request)
    if isinstance(subject, Response):
        return subject
    sub = _live_subscription(subject)
    if sub is None:
        return Response({"success": False, "message": "There is no active subscription with a period end.",
                         "errors": {"code": "no_active_subscription"}}, status=status.HTTP_409_CONFLICT)
    if request.method == "GET":
        return Response({"success": True, "data": _subscription_data(sub)})
    raw = request.data.get("cancel") if hasattr(request.data, "get") else None
    if not isinstance(raw, bool):
        return Response({"success": False, "message": "cancel must be true or false.",
                         "errors": {"code": "bad_request"}}, status=status.HTTP_400_BAD_REQUEST)
    if sub.cancel_at_period_end != raw:
        from django.db import transaction

        from .models import FinancialAuditLog, Subscription

        with transaction.atomic():
            Subscription.objects.filter(pk=sub.pk).update(cancel_at_period_end=raw, updated_at=timezone.now())
            FinancialAuditLog.objects.create(
                actor=request.user, action="subscription.cancel_at_period_end" if raw else "subscription.cancel_undone",
                entity_type="Subscription", entity_ref=str(sub.uuid),
                before={"cancel_at_period_end": not raw}, after={"cancel_at_period_end": raw},
                context={"subject": f"{subject[0]}:{subject[1]}", "period_end": sub.current_period_end.isoformat()})
        sub.refresh_from_db()
    return Response({"success": True, "data": _subscription_data(sub)})


class OrderStatusView(generics.RetrieveAPIView):
    serializer_class = OrderSerializer
    permission_classes = [IsAuthenticated]
    lookup_field = "reference"

    def get_queryset(self):
        # Owner-scoped: own personal orders; company orders only for the company's current billing roles
        # (a removed member or a recruiter cannot read them, even orders they placed).
        from django.db.models import Q

        from .billing_access import billing_company

        mine = Q(user=self.request.user, company__isnull=True)
        company = billing_company(self.request.user)
        if company is not None:
            mine |= Q(company=company)
        return Order.objects.filter(mine)


def _invoice_data(inv) -> dict:
    return {
        "reference": inv.reference, "order": inv.order.reference, "status": inv.status, "total": inv.total,
        "currency": inv.currency, "issued_at": inv.issued_at, "created_at": inv.created_at,
        "items": [{"description": i.description, "quantity": i.quantity, "unit_amount": i.unit_amount,
                   "amount": i.amount} for i in inv.items.order_by("created_at")],
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def invoice_list(request):
    """The signed-in user's own invoices (receipt data). Nobody else's, ever.

    No kill switch on purpose (go-live gap list, p09): a paying user must be able to read invoices while checkout is off."""
    from .models import Invoice

    if request.query_params.get("scope") == "company":
        from django.conf import settings

        from .billing_access import billing_company

        company = billing_company(request.user)
        if company is None:
            return Response({"success": False, "message": "Only a company owner or admin can see company invoices.",
                             "errors": {"code": "company_billing_required"}}, status=status.HTTP_403_FORBIDDEN)
        rows = (Invoice.objects.filter(order__company=company).select_related("order")
                .prefetch_related("items").order_by("-created_at")[:200])
        return Response({"success": True, "data": {
            "company": {"id": company.pk, "name": company.name},
            "payments_enabled": bool(getattr(settings, "PAYMENTS_ENABLED", False)),
            "invoices": [_invoice_data(i) for i in rows]}})
    # A personal list never includes company invoices (they belong to the company, not the buyer).
    rows = (Invoice.objects.filter(order__user=request.user, order__company__isnull=True).select_related("order")
            .prefetch_related("items").order_by("-created_at")[:200])
    return Response({"success": True, "data": [_invoice_data(i) for i in rows]})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def invoice_detail(request, reference):
    """One invoice of the signed-in user. Another user's reference answers 404, the same as an unknown one."""
    from .models import Invoice

    from django.db.models import Q

    from .billing_access import billing_company

    company = billing_company(request.user)
    owner = Q(order__user=request.user, order__company__isnull=True)
    if company is not None:
        owner |= Q(order__company=company)  # the company's billing roles see every company invoice
    inv = (Invoice.objects.filter(owner, reference=reference).select_related("order", "order__company")
           .prefetch_related("items").first())
    if inv is None:
        return Response({"success": False, "message": "Not found"}, status=status.HTTP_404_NOT_FOUND)
    from . import invoices

    doc = invoices.invoice_document(inv)
    if request.query_params.get("view") == "html":
        from django.http import HttpResponse

        lang = "ar" if request.query_params.get("lang") == "ar" else "en"
        _subject, _text, html = invoices.render(doc, lang)
        return HttpResponse(f"<!doctype html><html lang=\"{lang}\" dir=\"{'rtl' if lang == 'ar' else 'ltr'}\">"
                            f"<head><meta charset=\"utf-8\"></head><body>{html}</body></html>",
                            content_type="text/html; charset=utf-8")
    return Response({"success": True, "data": {**_invoice_data(inv), "document": doc}})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def wallet_view(request):
    """The signed-in user's platform-credit wallet: derived balance + history."""
    from . import wallet
    currency = request.query_params.get("currency", "EGP")
    return Response({"success": True, "data": {
        "currency": currency,
        "balance": wallet.balance(request.user, currency),
        "history": wallet.history(request.user, currency),
    }})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def transaction_history(request):
    """The signed-in user's financial history (their orders + payments)."""
    orders = (Order.objects.filter(user=request.user)
              .select_related("package").order_by("-created_at")[:200])
    data = [{
        "reference": o.reference,
        "platform": o.platform_code,
        "description": o.package.name,
        "amount": o.total,
        "currency": o.currency,
        "status": o.status,
        "created_at": o.created_at,
    } for o in orders]
    return Response({"success": True, "data": data})


class WebhookView(APIView):
    """Provider webhook receiver: verify signature, dedup, process idempotently."""
    permission_classes = [AllowAny]

    def post(self, request, provider):
        provider = (provider or "").lower()
        try:
            adapter = get_provider(provider)
            event = adapter.parse_webhook(body=request.body, headers=dict(request.headers))
        except ProviderError as e:
            # Signature invalid or unparseable — record nothing actionable.
            from apps.core.admin_notifications import raise_notification

            raise_notification(
                category="payments", severity="high", title=f"Payment webhook rejected ({provider})",
                body=str(e)[:300], dedupe_key=f"webhook:{provider}:rejected", entity_ref=f"provider:{provider}",
            )
            return Response({"success": False, "message": str(e)},
                            status=status.HTTP_400_BAD_REQUEST)

        # Dedup on (provider, provider_event_id).
        obj, created = WebhookEvent.objects.get_or_create(
            provider=provider, provider_event_id=event["event_id"],
            defaults={
                "event_type": event.get("event_type", ""),
                "signature_valid": event.get("signature_valid", False),
                "payload": event.get("raw", {}),
                "status": WebhookEvent.Status.VERIFIED,
            },
        )
        if not created and obj.status == WebhookEvent.Status.PROCESSED:
            # Already processed — acknowledge without re-processing.
            return Response({"success": True, "message": "duplicate ignored"})

        # Resolve the payment by provider reference and finalize if paid —
        # but ONLY after the webhook's own reported amount+currency are
        # cross-checked against the Payment row we already created at
        # checkout time. A valid signature only proves the event came from
        # the provider; it does not prove the event is CONFIRMING what we
        # actually expect to be charged for this specific payment. Without
        # this check, a validly-signed webhook referencing the right
        # provider_reference but a different amount/currency (e.g. a stale
        # or mismatched event) could incorrectly mark an order paid.
        try:
            ref = event.get("provider_reference", "")
            payment = Payment.objects.filter(provider_reference=ref).select_related("order").first()
            outcome, detail = ("ignored", "")
            if payment:
                outcome, detail = webhook_events.apply(event, payment)
            if outcome == "mismatch":
                obj.status = WebhookEvent.Status.FAILED
                obj.error = detail
                obj.save(update_fields=["status", "error"])
                return Response(
                    {"success": False, "message": "amount/currency mismatch — not processed"},
                    status=status.HTTP_409_CONFLICT,
                )
            obj.status = WebhookEvent.Status.PROCESSED if outcome != "closed" else WebhookEvent.Status.IGNORED
            obj.error = detail if outcome == "closed" else ""
            obj.processed_at = timezone.now()
            obj.save(update_fields=["status", "error", "processed_at"])
        except Exception as e:  # pragma: no cover - defensive
            obj.status = WebhookEvent.Status.FAILED
            obj.error = str(e)
            obj.save(update_fields=["status", "error"])
            return Response({"success": False, "message": "processing error"},
                            status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response({"success": True})


def _webhook_amount_mismatch(event: dict, payment: Payment) -> str:
    """Return a non-empty error string if the webhook's reported amount or
    currency disagrees with the stored Payment row; empty string if they
    match or the provider adapter didn't surface amount/currency (older/
    other adapters) — absence is not treated as a mismatch so this stays
    backward-compatible with adapters that don't report these fields."""
    event_amount = event.get("amount")
    event_currency = event.get("currency")
    if event_amount is not None and int(event_amount) != int(payment.amount):
        return f"amount mismatch: webhook={event_amount} payment={payment.amount}"
    if event_currency and event_currency.upper() != (payment.currency or "").upper():
        return f"currency mismatch: webhook={event_currency} payment={payment.currency}"
    return ""

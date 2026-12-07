"""Master spec 9.3: the payment funnel, stage by stage, from rows that exist today.

Every stage names where its number comes from. A stage with no data source yet has count None and tracked False:
the page shows "not tracked" and never a made-up number. NOT_TRACKED lists them for the team.

Browser events (pricing viewed) are consent-gated, so they are a lower bound. Counts are rows in the window, not
unique visitors, and a stage is not forced to be smaller than the one before it.
"""
from __future__ import annotations

from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone
from django.utils.translation import gettext

from .models import (AddonPurchase, Dispute, Invoice, Order, Payment, PaymentAttempt, Refund, Subscription,
                     WebhookEvent)

ABANDON_AFTER_HOURS = 24  # an unpaid order this old with no failed payment counts as abandoned, not as an error


def _stage(key, label, count, source, *, note=""):
    # Strings are translated here; the msgids are the literals in funnel_stages below.
    return {"key": key, "label": gettext(label), "count": count, "tracked": count is not None,
            "source": gettext(source), "note": gettext(note) if note else ""}


def funnel_stages(*, since=None, until=None, currency=None, product_code=None) -> list[dict]:
    from apps.events.models import EventLog
    from apps.emails.models import EmailLog

    now = timezone.now()
    since = since or now - timedelta(days=30)
    until = until or now
    orders = Order.objects.filter(created_at__gte=since, created_at__lte=until)
    if currency:
        orders = orders.filter(currency=currency)
    if product_code:
        orders = orders.filter(product_code=product_code)
    pays = Payment.objects.filter(order__in=orders)
    paid_orders = orders.filter(status=Order.Status.PAID)
    events = EventLog.objects.filter(created_at__gte=since, created_at__lte=until)
    hooks = WebhookEvent.objects.filter(received_at__gte=since, received_at__lte=until)
    stale = now - timedelta(hours=ABANDON_AFTER_HOURS)

    viewed = events.filter(event_type="pricing_viewed").count()
    sessions = pays.exclude(provider_reference="").count()
    authorised = pays.filter(attempts__isnull=False).distinct().count()
    responded = pays.filter(attempts__http_status__isnull=False).distinct().count()
    succeeded = pays.filter(status=Payment.Status.SUCCEEDED).count()
    failed = pays.filter(status=Payment.Status.FAILED).count()
    cancelled = pays.filter(status=Payment.Status.CANCELLED).count()
    abandoned = (orders.filter(status__in=(Order.Status.CREATED, Order.Status.PENDING), created_at__lt=stale)
                 .exclude(payments__status__in=(Payment.Status.FAILED, Payment.Status.SUCCEEDED)).distinct().count())
    activated = _activated(paid_orders)
    invoices = Invoice.objects.filter(order__in=orders).count()
    receipts = EmailLog.objects.filter(mail_type="receipt", failed=False, sent_at__gte=since,
                                       sent_at__lte=until).count()
    repeat = _renewals(paid_orders)
    subs = Subscription.objects.filter(updated_at__gte=since, updated_at__lte=until)

    return [
        _stage("pricing_viewed", "Pricing page viewed", viewed,
               "Browser event pricing_viewed (only visitors who accepted analytics cookies, so a lower bound)"),
        _stage("plan_selected", "Offer / plan selected", None,
               "No event is written when a visitor picks a plan; only the later checkout call exists"),
        _stage("checkout_started", "Checkout started (order created)", orders.count(), "payments.Order rows"),
        _stage("session_created", "Checkout session created at the gateway", sessions,
               "Payments that hold a gateway reference"),
        _stage("redirect_opened", "Hosted checkout opened", None,
               "The redirect and the hosted page happen in the browser and at the gateway; nothing reports them back"),
        _stage("method_selected", "Payment method selected", None,
               "Chosen on the gateway's hosted page; nothing reports it back"),
        _stage("auth_initiated", "Payment authorisation initiated", authorised,
               "Payments with at least one provider call (PaymentAttempt)"),
        _stage("gateway_response", "Gateway response received", responded,
               "Payments with a provider call that returned an HTTP status"),
        _stage("succeeded", "Payment succeeded", succeeded, "Payments in status succeeded"),
        _stage("failed", "Payment failed (gateway error)", failed, "Payments in status failed",
               note="A failure the gateway or bank reported. Not the same as a visitor leaving."),
        _stage("cancelled", "Payment cancelled", cancelled, "Payments in status cancelled"),
        _stage("abandoned", "Abandoned (left without paying)", abandoned,
               "Orders still created or pending after 24 hours with no failed or succeeded payment"),
        _stage("webhook_received", "Webhook received", hooks.count(), "payments.WebhookEvent rows"),
        _stage("webhook_verified", "Webhook signature verified", hooks.filter(signature_valid=True).count(),
               "WebhookEvent rows with signature_valid"),
        _stage("reconciled", "Order reconciled with the gateway", None,
               "The daily reconciliation job gives only one summary per run, not a flag per order"),
        _stage("entitlement_active", "Entitlement activated", activated,
               "Paid orders that created a Subscription or an add-on purchase"),
        _stage("invoice_generated", "Invoice generated", invoices, "payments.Invoice rows"),
        _stage("receipt_delivered", "Receipt delivered", receipts,
               "Receipt emails that were sent (EmailLog, all sources: not filtered by currency or source code)"),
        _stage("renewed", "Subscription renewed (repeat paid order)", repeat,
               "Paid orders whose buyer already paid for the same package before"),
        _stage("cancel_requested", "Subscription set to cancel", subs.filter(cancel_at_period_end=True).count(),
               "Subscriptions with cancel at period end, last changed in the window"),
        _stage("refund_initiated", "Refund started", Refund.objects.filter(
            created_at__gte=since, created_at__lte=until, **({"currency": currency} if currency else {})).count(),
               "payments.Refund rows"),
        _stage("dispute_opened", "Dispute / chargeback opened", Dispute.objects.filter(
            created_at__gte=since, created_at__lte=until, **({"currency": currency} if currency else {})).count(),
               "payments.Dispute rows (entered by hand until a gateway sends them)"),
    ]


def _activated(paid_orders) -> int:
    ids = set(Subscription.objects.filter(order__in=paid_orders).values_list("order_id", flat=True))
    ids |= set(AddonPurchase.objects.filter(order__in=paid_orders).values_list("order_id", flat=True))
    return len(ids)


def _renewals(paid_orders) -> int:
    n = 0
    for o in paid_orders.only("user_id", "package_id", "created_at")[:5000]:
        if Order.objects.filter(user_id=o.user_id, package_id=o.package_id, status=Order.Status.PAID,
                                created_at__lt=o.created_at).exists():
            n += 1
    return n


def with_percent(stages: list[dict]) -> list[dict]:
    """Add percent_of_previous for the main path (stages that have a count and a tracked stage before them)."""
    path = ("pricing_viewed", "checkout_started", "session_created", "auth_initiated", "gateway_response",
            "succeeded", "entitlement_active", "invoice_generated")
    prev = None
    top = max([s["count"] for s in stages if s["count"]] or [0]) or 1
    for s in stages:
        s["width"] = round(100 * (s["count"] or 0) / top) if s["tracked"] else 0
        s["percent_of_previous"] = None
        if s["key"] in path and s["tracked"]:
            if prev:
                s["percent_of_previous"] = round(100 * s["count"] / prev, 1)
            prev = s["count"] or None
    return stages


def not_tracked(stages: list[dict]) -> list[dict]:
    return [s for s in stages if not s["tracked"]]


def by_source(*, since=None, until=None, currency=None) -> list[dict]:
    """Orders and paid orders per source code ("" = not attributed)."""
    now = timezone.now()
    qs = Order.objects.filter(created_at__gte=since or now - timedelta(days=30), created_at__lte=until or now)
    if currency:
        qs = qs.filter(currency=currency)
    rows = qs.values("product_code").annotate(
        orders=Count("pk"), paid=Count("pk", filter=Q(status=Order.Status.PAID))).order_by("product_code")
    return [{"code": r["product_code"], "orders": r["orders"], "paid": r["paid"]} for r in rows]

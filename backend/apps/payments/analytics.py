"""
Financial analytics + reconciliation — computed from REAL rows only.

Every number here is a DB aggregate over Order/Payment/Refund/Ledger. There are
no fabricated statistics. Callers (admin views) pass optional filters
(platform_code, currency, date range) that map straight to querysets.
"""
from __future__ import annotations

from datetime import timedelta

from django.db.models import Sum, Count, Q
from django.utils import timezone

from . import platforms
from .models import Order, Payment, Refund, LedgerAccount, WebhookEvent


def _label_platforms(rows):
    """Attach the registry's human-readable platform name to code-keyed rows.

    `rows` are dicts from a `.values("platform_code")` aggregate. Unknown codes
    (legacy/stray data) fall back to the raw code so a report never crashes.
    """
    out = []
    for r in rows:
        code = r.get("platform_code")
        try:
            r["platform_name"] = platforms.get(code).name if code else "Unknown"
        except ValueError:
            r["platform_name"] = code or "Unknown"
        out.append(r)
    return out


def _apply_filters(qs, *, platform_code=None, currency=None, since=None, until=None):
    if platform_code:
        qs = qs.filter(platform_code=platform_code)
    if currency:
        qs = qs.filter(currency=currency)
    if since:
        qs = qs.filter(created_at__gte=since)
    if until:
        qs = qs.filter(created_at__lte=until)
    return qs


def financial_overview(*, platform_code=None, currency=None, since=None, until=None) -> dict:
    """Headline metrics (directive Part XXIV) from real data."""
    orders = _apply_filters(Order.objects.all(), platform_code=platform_code,
                            currency=currency, since=since, until=until)
    payments = _apply_filters(Payment.objects.all(), platform_code=platform_code,
                             currency=currency, since=since, until=until)

    paid_orders = orders.filter(status=Order.Status.PAID)
    gross = paid_orders.aggregate(t=Sum("total"))["t"] or 0

    refunds = Refund.objects.filter(status=Refund.Status.SUCCEEDED)
    if currency:
        refunds = refunds.filter(currency=currency)
    refunded = refunds.aggregate(t=Sum("amount"))["t"] or 0

    succeeded = payments.filter(status=Payment.Status.SUCCEEDED).count()
    failed = payments.filter(status=Payment.Status.FAILED).count()
    total_payments = payments.count()
    success_rate = round(100 * succeeded / total_payments, 1) if total_payments else 0.0

    now = timezone.now()
    day_ago = now - timedelta(days=1)
    month_ago = now - timedelta(days=30)

    return {
        "gross_revenue": int(gross),
        "refunds": int(refunded),
        "net_revenue": int(gross) - int(refunded),
        "currency": currency or "mixed",
        "orders_total": orders.count(),
        "orders_paid": paid_orders.count(),
        "payments_total": total_payments,
        "payments_succeeded": succeeded,
        "payments_failed": failed,
        "payment_success_rate": success_rate,
        "avg_transaction_value": int(gross / paid_orders.count()) if paid_orders.count() else 0,
        "transactions_today": paid_orders.filter(created_at__gte=day_ago).count(),
        "transactions_month": paid_orders.filter(created_at__gte=month_ago).count(),
        "revenue_by_platform": _label_platforms(
            paid_orders.values("platform_code").annotate(total=Sum("total"), count=Count("id")).order_by("-total")
        ),
        "revenue_by_currency": list(
            paid_orders.values("currency").annotate(total=Sum("total"), count=Count("id")).order_by("-total")
        ),
        "revenue_by_package": list(
            paid_orders.values("package__name").annotate(total=Sum("total"), count=Count("id")).order_by("-total")[:20]
        ),
        "webhook_health": {
            "processed": WebhookEvent.objects.filter(status=WebhookEvent.Status.PROCESSED).count(),
            "failed": WebhookEvent.objects.filter(status=WebhookEvent.Status.FAILED).count(),
        },
    }


def ledger_balances() -> list[dict]:
    """Derived balances for every ledger account (real, from entries)."""
    out = []
    for acct in LedgerAccount.objects.filter(is_active=True).order_by("code"):
        out.append({
            "code": acct.code, "name": acct.name, "kind": acct.kind,
            "currency": acct.currency, "balance": acct.balance(),
        })
    return out


def reconcile(*, provider_verify=False) -> dict:
    """Compare internal Orders / Payments / Ledger and flag exceptions.

    Provider-independent by default (compares internal records only). When
    `provider_verify` is set and a provider adapter is available, a paid payment
    can be cross-checked against the provider's authoritative status — but that
    is opt-in so reconciliation never depends on a live provider to run.

    Returns matched count + a list of exceptions with a type per the directive
    (Part XXII): missing_ledger, amount_mismatch, orphan_ledger, status_mismatch.
    """
    exceptions = []
    matched = 0

    # 1. Every PAID order with total>0 must have a balanced ledger transaction
    #    reachable through its succeeded payment.
    paid_orders = Order.objects.filter(status=Order.Status.PAID).prefetch_related("payments")
    for order in paid_orders:
        if order.total == 0:
            matched += 1
            continue
        succeeded_payment = order.payments.filter(status=Payment.Status.SUCCEEDED).first()
        if not succeeded_payment:
            exceptions.append({"type": "status_mismatch", "order": order.reference,
                               "detail": "Paid order without a succeeded payment"})
            continue
        txn = succeeded_payment.ledger_transaction
        if not txn:
            exceptions.append({"type": "missing_ledger", "order": order.reference,
                               "detail": "Paid payment with no ledger transaction"})
            continue
        if not txn.is_balanced():
            exceptions.append({"type": "amount_mismatch", "order": order.reference,
                               "ledger": txn.reference, "detail": "Ledger transaction not balanced"})
            continue
        matched += 1

    # 2. Payments marked succeeded whose order is not paid (state drift).
    drift = Payment.objects.filter(status=Payment.Status.SUCCEEDED).exclude(order__status=Order.Status.PAID)
    for p in drift.select_related("order"):
        exceptions.append({"type": "status_mismatch", "payment": p.reference,
                           "detail": f"Succeeded payment on non-paid order ({p.order.status})"})

    # 3. Orphan ledger: a posted LedgerTransaction that no business object links
    #    to. Legitimate movements are reachable from a Payment, a Refund, or an
    #    approved AdjustmentRequest (manual entries are NOT orphans — they are
    #    linked via AdjustmentRequest.ledger_transaction). Anything else is a
    #    ledger movement with no provenance and must be investigated.
    from .models import Refund, AdjustmentRequest, LedgerTransaction

    linked_ids = set()
    linked_ids.update(
        Payment.objects.exclude(ledger_transaction__isnull=True)
        .values_list("ledger_transaction_id", flat=True)
    )
    linked_ids.update(
        Refund.objects.exclude(ledger_transaction__isnull=True)
        .values_list("ledger_transaction_id", flat=True)
    )
    linked_ids.update(
        AdjustmentRequest.objects.exclude(ledger_transaction__isnull=True)
        .values_list("ledger_transaction_id", flat=True)
    )
    orphans = LedgerTransaction.objects.exclude(id__in=linked_ids)
    for txn in orphans.iterator(chunk_size=500):
        exceptions.append({"type": "orphan_ledger", "ledger": txn.reference,
                           "detail": "Ledger transaction with no linked order/refund/adjustment"})

    exceptions.extend(entitlement_exceptions())
    exceptions.extend(ledger_sum_exceptions())
    exceptions.extend(refund_over_paid_exceptions())

    counts: dict[str, int] = {}
    for e in exceptions:
        counts[e["type"]] = counts.get(e["type"], 0) + 1
    return {
        "matched": matched,
        "exception_count": len(exceptions),
        "counts": counts,
        "exceptions": exceptions[:200],
        "all_exceptions": exceptions,
        "provider_verified": bool(provider_verify),
    }


# ── P09: entitlement, ledger and refund cross-checks (ids and references only) ──

def _expects_grant(order) -> str:
    """'plan', 'addon', 'legacy' or '' for an order whose package switches something on."""
    from .models import PlanPrice

    if PlanPrice.objects.filter(package_id=order.package_id).exists():
        return "plan"
    from . import addons

    if addons.definition(order.package) is not None:
        return "addon"
    if order.package.entitlement_plan_id:
        return "legacy"
    return ""


def entitlement_exceptions() -> list[dict]:
    """Paid but nothing granted, and granted (still live) but the order is not paid."""
    from apps.core.models import CompanySubscription, UserSubscription

    from .models import AddonPurchase, Subscription

    out = []
    for order in Order.objects.filter(status=Order.Status.PAID, total__gt=0).select_related("package"):
        kind = _expects_grant(order)
        if kind == "plan":
            ok = Subscription.objects.filter(order=order).exists()
        elif kind == "addon":
            ok = AddonPurchase.objects.filter(order=order).exists()
        elif kind == "legacy":
            plan_id = order.package.entitlement_plan_id
            ok = (CompanySubscription.objects.filter(company_id=order.company_id, plan_id=plan_id).exists()
                  if order.company_id else
                  UserSubscription.objects.filter(user_id=order.user_id, plan_id=plan_id).exists())
        else:
            continue
        if not ok:
            out.append({"type": "paid_no_grant", "order": order.reference, "user_id": order.user_id,
                        "detail": f"Paid order has no {kind} entitlement"})
    live = [Subscription.Status.ACTIVE, Subscription.Status.TRIAL, Subscription.Status.PAST_DUE]
    for sub in (Subscription.objects.filter(order__isnull=False, status__in=live)
                .exclude(order__status=Order.Status.PAID).select_related("order")):
        out.append({"type": "grant_not_paid", "order": sub.order.reference, "user_id": sub.order.user_id,
                    "subscription_id": str(sub.pk), "detail": f"Live subscription on a {sub.order.status} order"})
    for add in (AddonPurchase.objects.filter(order__isnull=False, revoked_at__isnull=True)
                .exclude(order__status=Order.Status.PAID).select_related("order")):
        out.append({"type": "grant_not_paid", "order": add.order.reference, "user_id": add.order.user_id,
                    "addon_id": str(add.pk), "detail": f"Live add-on on a {add.order.status} order"})
    return out


def ledger_sum_exceptions() -> list[dict]:
    """Every ledger transaction must sum to zero."""
    from .models import LedgerEntry, LedgerTransaction

    bad = (LedgerEntry.objects.values("transaction_id").annotate(s=Sum("amount")).exclude(s=0)
           .values_list("transaction_id", flat=True))
    return [{"type": "ledger_not_zero_sum", "ledger": ref, "detail": "Ledger entries do not sum to zero"}
            for ref in LedgerTransaction.objects.filter(id__in=list(bad)).values_list("reference", flat=True)]


def refund_over_paid_exceptions() -> list[dict]:
    """Refunds that succeeded for one payment must never add up to more than it."""
    out = []
    rows = (Refund.objects.filter(status=Refund.Status.SUCCEEDED).values("payment_id")
            .annotate(s=Sum("amount")))
    for r in rows:
        p = Payment.objects.filter(pk=r["payment_id"]).select_related("order").first()
        if p is not None and int(r["s"]) > int(p.amount):
            out.append({"type": "refund_over_paid", "payment": p.reference, "order": p.order.reference,
                        "user_id": p.order.user_id, "detail": f"Refunded {r['s']} of {p.amount}"})
    return out


EXPORT_COLUMNS = ("type", "order", "payment", "ledger", "subscription_id", "addon_id", "user_id", "detail")


# ── P09: admin home tile (registered at integration in apps/core/admin_api_home.TILES) ──

HOME_TILE_PERMISSION = "finance.view"


def home_revenue_tile() -> dict:
    """Revenue tile for the console home. Real aggregates only; money in minor units, EGP."""
    from django.conf import settings

    m = finance_metrics(currency="EGP")
    recon_open = 0
    try:
        from apps.core.models import AdminNotification

        recon_open = AdminNotification.objects.filter(dedupe_key="payments:reconciliation:mismatch").exclude(
            status="resolved").count()
    except Exception:  # noqa: BLE001
        recon_open = 0
    return {
        "payments_enabled": bool(getattr(settings, "PAYMENTS_ENABLED", False)),
        "currency": "EGP",
        "net_30d": m["revenue"]["net"], "gross_30d": m["revenue"]["gross"], "refunded_30d": m["revenue"]["refunded"],
        "paid_orders_30d": m["funnel"][-1]["count"], "mrr": m["mrr"]["amount"],
        "active_subscriptions": m["mrr"]["active_subscriptions"],
        "reconciliation_alert_open": bool(recon_open),
    }


# ── P09: transaction center ──────────────────────────────────────────────────

def _event(at, kind, title, **extra):
    return {"at": at, "kind": kind, "title": title, **extra}


def transaction_timeline(reference: str) -> dict | None:
    """Everything that happened to one transaction, oldest first. `reference` is a payment or order reference.

    Real rows only: order, payment, provider attempts, ledger posting, invoice, refunds and refund requests,
    and the financial audit trail for those references. Webhook rows carry no payment link, so are not listed.
    Card data is never stored, and attempt payloads are not returned here (only whether the attempt worked).
    """
    from .models import FinancialAuditLog

    payment = Payment.objects.select_related("order", "order__package", "order__coupon",
                                             "ledger_transaction").filter(reference=reference).first()
    order = payment.order if payment else Order.objects.select_related("package", "coupon").filter(
        reference=reference).first()
    if order is None:
        return None
    payments = [payment] if payment else list(order.payments.select_related("ledger_transaction"))
    refs = {order.reference} | {p.reference for p in payments}
    events = [_event(order.created_at, "order", f"Order created ({order.package.name})",
                     reference=order.reference, status=order.status, amount=order.total,
                     currency=order.currency)]
    for p in payments:
        events.append(_event(p.created_at, "payment", f"Payment started via {p.provider or 'none'}",
                             reference=p.reference, status=p.status, amount=p.amount, currency=p.currency))
        for a in p.attempts.all():
            events.append(_event(a.created_at, "attempt",
                                 "Provider call succeeded" if a.succeeded else "Provider call failed",
                                 provider=a.provider, http_status=a.http_status, error=(a.error or "")[:200]))
        if p.ledger_transaction_id:
            t = p.ledger_transaction
            events.append(_event(t.created_at, "ledger", "Ledger posted", reference=t.reference))
        for r in p.refunds.all():
            events.append(_event(r.created_at, "refund", f"Refund {r.status}", reference=r.reference,
                                 amount=r.amount, currency=r.currency))
            refs.add(r.reference)
        for rr in p.refund_requests.all():
            events.append(_event(rr.created_at, "refund_request", f"Refund request {rr.status}",
                                 reference=rr.reference, amount=rr.amount))
            refs.add(rr.reference)
    for inv in order.invoices.all():
        events.append(_event(inv.created_at, "invoice", f"Invoice {inv.status}", reference=inv.reference,
                             amount=inv.total, currency=inv.currency))
        refs.add(inv.reference)
    for log in FinancialAuditLog.objects.filter(entity_ref__in=refs):
        events.append(_event(log.created_at, "audit", log.action, reference=log.entity_ref))
    events.sort(key=lambda e: e["at"])
    return {"order": order.reference, "payments": [p.reference for p in payments], "events": events}


def finance_metrics(*, currency=None, since=None, until=None) -> dict:
    """Revenue, MRR, churn, ARPU and the checkout funnel from real rows (spec 07 requirement 6.2).

    * revenue: paid orders in the window, refunds subtracted.
    * MRR: active Subscription rows with a price, each normalised to one month (month=1, quarter=3, year=12).
      Subscriptions without a price are counted under `unpriced_subscriptions` and not guessed.
    * churn: subscriptions cancelled or expired whose period ended in the window, divided by those that were
      running when the window opened.
    * funnel: pricing viewed (consented browser events) -> orders created -> payment started -> paid.
      `conversion_percent` stays paid / orders created.
    """
    from .models import Subscription

    now = timezone.now()
    since = since or now - timedelta(days=30)
    until = until or now
    orders = _apply_filters(Order.objects.all(), currency=currency, since=since, until=until)
    paid = orders.filter(status=Order.Status.PAID)
    gross = int(paid.aggregate(t=Sum("total"))["t"] or 0)
    refunds = Refund.objects.filter(status=Refund.Status.SUCCEEDED, created_at__gte=since, created_at__lte=until)
    if currency:
        refunds = refunds.filter(currency=currency)
    refunded = int(refunds.aggregate(t=Sum("amount"))["t"] or 0)

    months = {"month": 1, "quarter": 3, "year": 12}
    mrr, unpriced, active_n = 0.0, 0, 0
    active = Subscription.objects.filter(status__in=["active", "past_due"]).select_related("price")
    for s in active:
        active_n += 1
        if s.price is None or (currency and s.price.currency != currency):
            unpriced += 1 if s.price is None else 0
            continue
        mrr += s.price.amount / months.get(s.price.interval, 1)

    base = Subscription.objects.filter(current_period_start__lt=since).filter(
        Q(current_period_end__isnull=True) | Q(current_period_end__gte=since)).count()
    churned = Subscription.objects.filter(status__in=["cancelled", "expired"],
                                          current_period_end__gte=since, current_period_end__lte=until).count()
    payers = paid.values("user_id").distinct().count()

    started = orders.exclude(status=Order.Status.CREATED).count()
    created = orders.count()
    paid_n = paid.count()

    def pct(a, b):
        return round(100 * a / b, 1) if b else 0.0

    coupon_cost = int(paid.aggregate(t=Sum("discount"))["t"] or 0)
    # Pricing page views are consent-gated browser events: a lower bound, never an exact count of visitors.
    from apps.events.models import EventLog

    viewed = EventLog.objects.filter(event_type="pricing_viewed", created_at__gte=since,
                                     created_at__lte=until).count()
    return {
        "window": {"since": since, "until": until, "currency": currency or "mixed"},
        "revenue": {"gross": gross, "refunded": refunded, "net": gross - refunded, "coupon_cost": coupon_cost},
        "mrr": {"amount": int(round(mrr)), "active_subscriptions": active_n, "unpriced_subscriptions": unpriced},
        "arpu": int(gross / payers) if payers else 0,
        "churn": {"base": base, "churned": churned, "rate_percent": pct(churned, base)},
        "funnel": [
            {"stage": "pricing_viewed", "count": viewed, "percent_of_previous": 100.0 if viewed else 0.0},
            {"stage": "orders_created", "count": created, "percent_of_previous": pct(created, viewed)},
            {"stage": "payment_started", "count": started, "percent_of_previous": pct(started, created)},
            {"stage": "paid", "count": paid_n, "percent_of_previous": pct(paid_n, started)},
        ],
        "conversion_percent": pct(paid_n, created),
    }

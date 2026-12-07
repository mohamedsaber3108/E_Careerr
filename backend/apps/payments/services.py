"""
Payment orchestration services.

Ties the commerce layer to the ledger and to entitlements:
  create_order  -> price a package (+coupon)
  mark_order_paid -> post a balanced ledger transaction, issue invoice,
                     grant the entitlement, write an audit event — all atomic
                     and idempotent.

No fake money movement: `mark_order_paid` is only called after a provider
confirms payment (verify or a signature-valid webhook).
"""
from __future__ import annotations

import logging

from django.db import transaction as db_transaction
from django.utils import timezone

from apps.core.models import SubscriptionPlan, CompanySubscription, UserSubscription

from .models import Order, Payment, Invoice, InvoiceItem, Package, Coupon, FinancialAuditLog
from .ledger import post_transaction, Posting, get_or_create_account
from .references import Platform


def _ensure_core_accounts(platform_code: str, currency: str):
    """Ensure the standing ledger accounts used by a sale exist."""
    get_or_create_account(
        f"cash:provider:{currency.lower()}", name=f"Cash in provider ({currency})",
        kind="asset", currency=currency,
    )
    plat = dict(Platform.CHOICES).get(platform_code, "Career")
    get_or_create_account(
        f"revenue:{platform_code.lower()}:{currency.lower()}",
        name=f"Revenue — {plat} ({currency})", kind="revenue", currency=currency,
    )


def clean_source_code(raw) -> str:
    """A source code (master spec 9.2) as stored on an order: upper case, and only if it is on the active
    payments.SourceCode list. Anything else gives "" (the sale is simply not attributed; checkout is not refused)."""
    from .models import SourceCode

    code = str(raw or "").strip().upper()[:10]
    if code and SourceCode.objects.filter(code=code, is_active=True).exists():
        return code
    return ""


def create_order(*, user, package: Package, company=None, coupon: Coupon | None = None,
                 product_code: str = "") -> Order:
    from .price_schedule import checkout_price

    subtotal = checkout_price(user, package)  # a renewing subscriber keeps a grandfathered price
    discount = coupon.discount_for(subtotal) if coupon else 0
    total = max(0, subtotal - discount)
    order = Order.objects.create(
        platform_code=package.platform_code,
        user=user,
        company=company,
        package=package,
        coupon=coupon,
        subtotal=subtotal,
        discount=discount,
        total=total,
        currency=package.currency,
        status=Order.Status.CREATED,
        product_code=clean_source_code(product_code),
    )
    return order


class OrderClosed(ValueError):
    """The order was cancelled or refunded, so a payment cannot complete it."""


@db_transaction.atomic
def mark_order_paid(*, order: Order, payment: Payment, actor=None) -> Order:
    """Finalize a paid order: ledger, invoice, entitlement, audit — idempotent.

    Safe to call more than once (e.g. webhook + verify race): the ledger posting
    is keyed on the order reference, entitlement grant is get_or_create, and the
    status flip is a no-op if already paid.
    """
    if order.status == Order.Status.PAID:
        return order
    if order.status in (Order.Status.CANCELLED, Order.Status.REFUNDED):
        # A late payment must never complete a closed order. The caller records it for a refund review.
        raise OrderClosed(f"Order {order.reference} is {order.status}")

    currency = order.currency
    _ensure_core_accounts(order.platform_code, currency)

    # Double-entry: debit provider-cash asset, credit platform revenue.
    if order.total > 0:
        txn = post_transaction(
            idempotency_key=f"order-paid:{order.reference}",
            platform_code=order.platform_code,
            description=f"Payment for order {order.reference}",
            context={"order": order.reference, "payment": payment.reference},
            postings=[
                Posting(account_code=f"cash:provider:{currency.lower()}", amount=order.total, currency=currency),
                Posting(account_code=f"revenue:{order.platform_code.lower()}:{currency.lower()}", amount=-order.total, currency=currency),
            ],
        )
        payment.ledger_transaction = txn
        payment.save(update_fields=["ledger_transaction"])

    # Invoice (issued + paid).
    invoice = Invoice.objects.create(
        order=order, status=Invoice.Status.PAID, total=order.total,
        currency=currency, issued_at=timezone.now(),
    )
    InvoiceItem.objects.create(
        invoice=invoice, description=order.package.name, quantity=1,
        unit_amount=order.subtotal, amount=order.total,
    )
    from . import invoices

    invoices.add_vat_line(invoice)  # VAT split by the terms fixed at order time; net + VAT == total

    # Grant entitlement (employer packages map to CompanySubscription).
    _grant_entitlement(order)
    _grant_catalogue_subscription(order)  # in addition to the legacy rows above, never instead of them

    # Flip statuses.
    order.status = Order.Status.PAID
    order.save(update_fields=["status", "updated_at"])
    if payment.can_transition_to(Payment.Status.SUCCEEDED):
        payment.status = Payment.Status.SUCCEEDED
        payment.save(update_fields=["status", "updated_at"])

    FinancialAuditLog.objects.create(
        actor=actor, action="order.paid", entity_type="Order",
        entity_ref=order.reference,
        after={"status": "paid", "total": order.total, "currency": currency},
        context={"payment": payment.reference},
    )

    # Spec 07 task 7: report counters and the referral reward. Its own savepoint, so a problem here
    # can never undo a payment that has already been verified.
    try:
        with db_transaction.atomic():
            from . import promotions

            promotions.on_order_paid(order)
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("promotion bookkeeping failed for %s", order.reference)
    return order


def refundable_amount(payment: Payment) -> int:
    """What is still refundable: the paid amount minus every refund that succeeded or is being processed."""
    from django.db.models import Sum

    from .models import Refund

    done = (Refund.objects.filter(payment=payment, status__in=[Refund.Status.SUCCEEDED, Refund.Status.PROCESSING])
            .aggregate(t=Sum("amount"))["t"] or 0)
    return max(0, int(payment.amount) - int(done))


def refund_payment(*, payment: Payment, amount: int | None = None, reason: str = "", actor=None,
                   provider_already_refunded: bool = False, provider_refund_id: str = ""):
    """Issue a refund: provider refund → ledger REVERSAL → status → audit.

    - `amount` in minor units; defaults to the full payment amount.
    - Idempotent per (payment, reason-scoped key): the reversal ledger posting is
      keyed so a retry won't double-reverse.
    - Never mutates a balance directly — it posts a reversing double entry.
    - `provider_already_refunded`: the gateway itself reported the refund (webhook), so it is not called again.
    Three steps: the PROCESSING Refund row is saved first (its own transaction), then the provider is called,
    then the ledger, status and audit are written. If the last step fails after the provider moved money, the
    PROCESSING row stays behind for reconciliation instead of the whole refund rolling back.
    shortcut: when the caller already holds a transaction (a webhook, a test) the steps share it, as before.
    Returns the Refund row.
    """
    refund = begin_refund(payment=payment, amount=amount, reason=reason,
                          provider_already_refunded=provider_already_refunded,
                          provider_refund_id=provider_refund_id)
    return complete_refund(refund, actor=actor, provider_already_refunded=provider_already_refunded)


@db_transaction.atomic
def begin_refund(*, payment: Payment, amount: int | None = None, reason: str = "",
                 provider_already_refunded: bool = False, provider_refund_id: str = ""):
    """Validate and save the PROCESSING Refund row (counts against the refundable amount at once)."""
    from .models import Refund

    payment = Payment.objects.select_for_update().get(pk=payment.pk)  # serialise refunds of one payment
    if payment.status != Payment.Status.SUCCEEDED:
        raise ValueError("Only a succeeded payment can be refunded")

    left = refundable_amount(payment)
    refund_amount = int(amount) if amount is not None else left
    if refund_amount <= 0 or refund_amount > left:
        raise ValueError("Invalid refund amount")

    return Refund.objects.create(
        payment=payment, amount=refund_amount, currency=payment.currency,
        reason=reason, status=Refund.Status.PROCESSING, provider=payment.provider or "",
        provider_refund_id=provider_refund_id or "",
    )


def complete_refund(refund, *, actor=None, provider_already_refunded: bool = False):
    """Call the provider for a PROCESSING refund, then book it. A declined refund is returned as FAILED."""
    from .models import Refund
    from .providers import get_provider, ProviderError

    payment = refund.payment
    refund_amount = refund.amount
    if payment.provider and payment.provider_reference and not provider_already_refunded:
        try:
            provider = get_provider(payment.provider)
            result = provider.refund_payment(
                provider_reference=payment.provider_reference, amount=refund_amount,
            )
            refund.provider_reference = result.provider_reference
            if result.ok:
                refund.provider_refund_id = result.provider_reference or ""
            refund.status = Refund.Status.SUCCEEDED if result.ok else Refund.Status.FAILED
        except ProviderError as e:
            refund.status = Refund.Status.FAILED
            refund.save(update_fields=["status"])
            FinancialAuditLog.objects.create(
                actor=actor, action="refund.failed", entity_type="Refund",
                entity_ref=refund.reference, context={"error": str(e), "payment": payment.reference},
            )
            raise
    else:
        refund.status = Refund.Status.SUCCEEDED  # internal/free order reversal

    if refund.status == Refund.Status.FAILED:
        # The provider declined: no money moved, so nothing is reversed in the ledger and nothing is revoked.
        refund.save(update_fields=["provider_reference", "status"])
        FinancialAuditLog.objects.create(
            actor=actor, action="refund.failed", entity_type="Refund", entity_ref=refund.reference,
            context={"payment": payment.reference, "reason": "provider declined"})
        return refund

    # The gateway accepted it: keep its refund id on the still-PROCESSING row before booking, so a failure while
    # booking leaves an orphan the reconciliation job can match, not a refund nobody can trace.
    refund.save(update_fields=["provider_reference", "provider_refund_id"])
    return _book_refund(refund, actor=actor)


@db_transaction.atomic
def _book_refund(refund, *, actor=None):
    """Ledger reversal, payment/order status, entitlement and audit for a refund the provider accepted."""
    payment = Payment.objects.select_for_update().select_related("order").get(pk=refund.payment_id)
    refund_amount, reason = refund.amount, refund.reason
    currency, order = refund.currency, payment.order

    # Ledger reversal: debit revenue, credit provider-cash (mirror of the sale).
    _ensure_core_accounts(order.platform_code, currency)
    if refund_amount > 0:
        txn = post_transaction(
            idempotency_key=f"refund:{refund.reference}",
            platform_code=order.platform_code,
            description=f"Refund for order {order.reference}",
            context={"order": order.reference, "payment": payment.reference, "refund": refund.reference},
            postings=[
                Posting(account_code=f"revenue:{order.platform_code.lower()}:{currency.lower()}", amount=refund_amount, currency=currency),
                Posting(account_code=f"cash:provider:{currency.lower()}", amount=-refund_amount, currency=currency),
            ],
        )
        refund.ledger_transaction = txn

    refund.save(update_fields=["provider_reference", "provider_refund_id", "status", "ledger_transaction"])

    # Status transitions: full refund flips payment+order to refunded.
    is_full_refund = refundable_amount(payment) == 0  # this refund already counts (PROCESSING/SUCCEEDED)
    if is_full_refund and payment.can_transition_to(Payment.Status.REFUNDED):
        payment.status = Payment.Status.REFUNDED
        payment.save(update_fields=["status", "updated_at"])
        order.status = Order.Status.REFUNDED
        order.save(update_fields=["status", "updated_at"])

    # Entitlement reconciliation (directive item 12). Documented policy:
    #   - A FULL refund (refund_amount == payment.amount) revokes whatever
    #     entitlement that order's package granted — the subscription moves
    #     to CANCELLED. This mirrors AdjustmentRequest/subscription-status
    #     vocabulary (STATUS_CHOICES already includes "cancelled") rather
    #     than inventing a new status.
    #   - A PARTIAL refund (refund_amount < payment.amount) NEVER changes
    #     entitlement status. There is no proportional/pro-rata downgrade —
    #     this platform does not have per-unit entitlement granularity
    #     (CompanySubscription/UserSubscription is a flat plan reference,
    #     not a credit balance), so a partial refund is purely a financial
    #     adjustment with no entitlement consequence until/unless a future
    #     product decision adds metered entitlements.
    #   - Revocation NEVER rewrites ledger history — it only changes the
    #     SubscriptionPlan status row, a completely separate table from the
    #     ledger, which this function has already finished posting to above.
    if is_full_refund:
        _revoke_entitlement(order)

    FinancialAuditLog.objects.create(
        actor=actor, action="refund.issued", entity_type="Refund",
        entity_ref=refund.reference,
        after={"amount": refund_amount, "currency": currency, "status": refund.status,
              "entitlement_revoked": is_full_refund},
        context={"payment": payment.reference, "order": order.reference, "reason": reason},
    )
    return refund


DEFAULT_REFUND_APPROVAL_THRESHOLD = 0  # minor units; 0 means every refund needs a second staff member


def refund_approval_threshold() -> int:
    """PricingSetting `refund_approval` {"threshold_minor": n}. Refunds ABOVE n need requester + different approver."""
    from .models import PricingSetting

    row = PricingSetting.objects.filter(key="refund_approval").first()
    try:
        value = int((row.value_json or {}).get("threshold_minor")) if row else DEFAULT_REFUND_APPROVAL_THRESHOLD
    except (TypeError, ValueError):
        value = DEFAULT_REFUND_APPROVAL_THRESHOLD
    return max(0, value)


def refund_needs_second_approver(amount: int, payment: Payment | None = None) -> bool:
    """With `payment`, the threshold is compared with what is already refunded on it plus this amount, so a payment
    cannot be refunded in several single-person pieces that together pass the threshold."""
    already = int(payment.amount) - refundable_amount(payment) if payment is not None else 0
    return int(amount) + already > refund_approval_threshold()


def request_refund(*, requester, payment: Payment, amount: int | None = None, reason: str = ""):
    """Create a PENDING RefundRequest — the maker step (directive item 13).

    Does NOT touch the ledger, provider, or Payment/Order status at all —
    that only happens in `approve_refund_request`, by a DIFFERENT admin.
    """
    from .models import RefundRequest

    if not reason:
        raise ValueError("A reason is required for a refund request")
    if payment.status != Payment.Status.SUCCEEDED:
        raise ValueError("Only a succeeded payment can be refunded")
    left = refundable_amount(payment)
    refund_amount = int(amount) if amount is not None else left
    if refund_amount <= 0 or refund_amount > left:
        raise ValueError("Invalid refund amount")

    req = RefundRequest.objects.create(
        payment=payment, amount=refund_amount, currency=payment.currency,
        reason=reason, requested_by=requester,
    )
    FinancialAuditLog.objects.create(
        actor=requester, action="refund_request.requested", entity_type="RefundRequest",
        entity_ref=req.reference,
        after={"amount": refund_amount, "currency": payment.currency},
        context={"payment": payment.reference, "reason": reason},
    )
    return req


class RefundDeclined(ValueError):
    """The provider declined the refund. The request stays PENDING so it can be retried or rejected."""


def approve_refund_request(*, refund_request, approver):
    """Approve a RefundRequest and EXECUTE the real refund — the checker
    step. Requester != approver (dual control), same rule as adjustments.

    Step 1 locks the request and claims it: the PROCESSING Refund row is saved and linked as executed_refund while
    the request is still PENDING, so a second approver is refused. Step 2 calls the provider with no lock held.
    Step 3 marks the request APPROVED. A refund the provider declined is kept as a FAILED Refund (audited), the
    claim is released, the request stays PENDING and RefundDeclined is raised.
    """
    from .models import Refund, RefundRequest

    refund = _claim_refund_request(refund_request=refund_request, approver=approver)
    try:
        refund = complete_refund(refund, actor=approver)
    except Exception:
        RefundRequest.objects.filter(pk=refund_request.pk).update(executed_refund=None)  # provider error: retryable
        raise
    if refund.status == Refund.Status.FAILED:
        RefundRequest.objects.filter(pk=refund_request.pk).update(executed_refund=None)
        raise RefundDeclined("The provider declined the refund; the request stays pending")
    _finish_refund_request(refund_request=refund_request, approver=approver, refund=refund)
    refund_request.refresh_from_db()
    return refund_request


@db_transaction.atomic
def _claim_refund_request(*, refund_request, approver):
    from .models import RefundRequest

    refund_request = RefundRequest.objects.select_for_update().get(pk=refund_request.pk)
    if refund_request.status != RefundRequest.Status.PENDING or refund_request.executed_refund_id:
        raise ValueError("Refund request is not pending")
    if refund_request.requested_by_id == getattr(approver, "id", None):
        raise ValueError("Approver must be different from the requester (dual control)")

    refund = begin_refund(payment=refund_request.payment, amount=refund_request.amount,
                          reason=refund_request.reason)
    refund_request.executed_refund = refund
    refund_request.save(update_fields=["executed_refund"])
    return refund


@db_transaction.atomic
def _finish_refund_request(*, refund_request, approver, refund):
    from .models import RefundRequest

    refund_request = RefundRequest.objects.select_for_update().get(pk=refund_request.pk)
    refund_request.status = RefundRequest.Status.APPROVED
    refund_request.approved_by = approver
    refund_request.executed_refund = refund
    refund_request.resolved_at = timezone.now()
    refund_request.save(update_fields=["status", "approved_by", "executed_refund", "resolved_at"])

    FinancialAuditLog.objects.create(
        actor=approver, action="refund_request.approved", entity_type="RefundRequest",
        entity_ref=refund_request.reference,
        before={"status": "pending"},
        after={"status": "approved", "refund": refund.reference},
    )
    return refund


def reject_refund_request(*, refund_request, approver, note: str = ""):
    from .models import RefundRequest

    if refund_request.status != RefundRequest.Status.PENDING or refund_request.executed_refund_id:
        raise ValueError("Refund request is not pending")  # or an approval is executing it right now
    refund_request.status = RefundRequest.Status.REJECTED
    refund_request.approved_by = approver
    refund_request.resolved_at = timezone.now()
    refund_request.save(update_fields=["status", "approved_by", "resolved_at"])
    FinancialAuditLog.objects.create(
        actor=approver, action="refund_request.rejected", entity_type="RefundRequest",
        entity_ref=refund_request.reference, context={"note": note},
    )
    return refund_request


def request_adjustment(*, requester, account_code, counter_account_code, amount,
                       currency="EGP", reason="", platform_code=Platform.CAREER):
    """Create a PENDING manual adjustment (no ledger movement yet)."""
    from .models import AdjustmentRequest
    if not reason:
        raise ValueError("A reason is required for a manual adjustment")
    if int(amount) == 0:
        raise ValueError("Adjustment amount cannot be zero")
    adj = AdjustmentRequest.objects.create(
        platform_code=platform_code,
        account_code=account_code,
        counter_account_code=counter_account_code,
        amount=int(amount), currency=currency, reason=reason,
        requested_by=requester,
    )
    FinancialAuditLog.objects.create(
        actor=requester, action="adjustment.requested", entity_type="AdjustmentRequest",
        entity_ref=adj.reference,
        after={"amount": int(amount), "currency": currency, "account": account_code},
        context={"reason": reason},
    )
    return adj


@db_transaction.atomic
def approve_adjustment(*, adjustment, approver):
    """Approve + POST a pending adjustment. Requester != approver (dual control)."""
    from django.utils import timezone
    from .models import AdjustmentRequest
    if adjustment.status != AdjustmentRequest.Status.PENDING:
        raise ValueError("Adjustment is not pending")
    if adjustment.requested_by_id == getattr(approver, "id", None):
        raise ValueError("Approver must be different from the requester (dual control)")

    txn = post_transaction(
        idempotency_key=f"adjustment:{adjustment.reference}",
        platform_code=adjustment.platform_code,
        description=f"Manual adjustment {adjustment.reference}: {adjustment.reason}"[:255],
        context={"adjustment": adjustment.reference, "reason": adjustment.reason},
        postings=[
            Posting(account_code=adjustment.account_code, amount=adjustment.amount, currency=adjustment.currency),
            Posting(account_code=adjustment.counter_account_code, amount=-adjustment.amount, currency=adjustment.currency),
        ],
    )
    adjustment.status = AdjustmentRequest.Status.APPROVED
    adjustment.approved_by = approver
    adjustment.ledger_transaction = txn
    adjustment.resolved_at = timezone.now()
    adjustment.save(update_fields=["status", "approved_by", "ledger_transaction", "resolved_at"])

    FinancialAuditLog.objects.create(
        actor=approver, action="adjustment.approved", entity_type="AdjustmentRequest",
        entity_ref=adjustment.reference,
        before={"status": "pending"}, after={"status": "approved", "ledger": txn.reference},
    )
    return adjustment


def reject_adjustment(*, adjustment, approver, note=""):
    from django.utils import timezone
    from .models import AdjustmentRequest
    if adjustment.status != AdjustmentRequest.Status.PENDING:
        raise ValueError("Adjustment is not pending")
    adjustment.status = AdjustmentRequest.Status.REJECTED
    adjustment.approved_by = approver
    adjustment.resolved_at = timezone.now()
    adjustment.save(update_fields=["status", "approved_by", "resolved_at"])
    FinancialAuditLog.objects.create(
        actor=approver, action="adjustment.rejected", entity_type="AdjustmentRequest",
        entity_ref=adjustment.reference, context={"note": note},
    )
    return adjustment


def _revoke_entitlement(order: Order):
    """Inverse of `_grant_entitlement`: on a FULL refund, cancel whatever
    subscription that order's package activated. Resolves the same way
    `_grant_entitlement` does (order.package.entitlement_plan +
    order.company_id/order.user) since no stored link exists from the
    subscription back to the order that granted it (see directive note:
    this means two orders for the same plan+subject can't be individually
    attributed — refunding one will cancel the shared subscription row
    even if another order for the same plan is still legitimately paid;
    this is a known limitation of the current one-row-per-(subject,plan)
    entitlement model, not something this function can fix by itself).

    Never touches the ledger — only PROTECT/CASCADE-safe status columns on
    CompanySubscription/UserSubscription.
    """
    from .models import Subscription

    Subscription.objects.filter(order=order).exclude(status=Subscription.Status.CANCELLED).update(
        status=Subscription.Status.CANCELLED)
    from .models import AddonPurchase

    AddonPurchase.objects.filter(order=order, revoked_at__isnull=True).update(revoked_at=timezone.now())
    plan: SubscriptionPlan | None = order.package.entitlement_plan
    if not plan:
        return
    if order.company_id:
        CompanySubscription.objects.filter(
            company=order.company, plan=plan,
        ).exclude(status="cancelled").update(status="cancelled")
    else:
        UserSubscription.objects.filter(
            user=order.user, plan=plan,
        ).exclude(status="cancelled").update(status="cancelled")


GRACE_GRANT_REASON = "renewal grace"
_PRICE_MONTHS = {"month": 1, "quarter": 3, "year": 12}


def _grant_catalogue_subscription(order: Order):
    """Create or extend the catalogue `Subscription` for a paid plan order (MRR and churn read these rows).

    The plan comes from the PlanPrice linked to the order's package (newest version). A package with no such
    price (an add-on, a legacy package) gets no row. Renewing the same plan extends the current period from
    its end; a new or different plan starts now. Idempotent per order. The legacy tables are untouched.
    """
    from dateutil.relativedelta import relativedelta

    from .models import PlanPrice, Subscription

    if Subscription.objects.filter(order=order).exists():
        return None
    price = PlanPrice.objects.filter(package=order.package).select_related("plan").order_by("-version").first()
    if price is None:
        return None
    subject_type, subject_id = ("company", str(order.company_id)) if order.company_id else ("user", str(order.user_id))
    now = timezone.now()
    months = _PRICE_MONTHS.get(price.interval)
    from .models import Grant

    # A paid renewal ends any renewal-grace access given while payment was missing.
    Grant.objects.filter(target_type=subject_type, target_id=subject_id, reason=GRACE_GRANT_REASON,
                         revoked_at__isnull=True).update(revoked_at=now)
    live = (Subscription.objects.filter(subject_type=subject_type, subject_id=subject_id, plan=price.plan,
                                        status__in=[Subscription.Status.ACTIVE, Subscription.Status.PAST_DUE])
            .order_by("-current_period_start").first())
    if live is not None and months:
        base = live.current_period_end if live.current_period_end and live.current_period_end > now else now
        live.current_period_end = base + relativedelta(months=months)
        live.price, live.price_version, live.order = price, price.version, order
        live.status, live.cancel_at_period_end = Subscription.Status.ACTIVE, False
        live.save()
        return live
    return Subscription.objects.create(
        subject_type=subject_type, subject_id=subject_id, plan=price.plan, price=price,
        price_version=price.version, status=Subscription.Status.ACTIVE, current_period_start=now,
        current_period_end=(now + relativedelta(months=months)) if months else None, order=order)


def _grant_entitlement(order: Order):
    """Grant the package's entitlement to the order's subject.

    One plan definition, one grant path: an order billed to a Company activates
    a CompanySubscription; an order with no company (an individual purchase)
    activates a UserSubscription for the ordering user. Both reference the SAME
    SubscriptionPlan, so downstream gating is identical regardless of subject.
    Idempotent via get_or_create (safe under the webhook+verify retry race).
    """
    plan: SubscriptionPlan | None = order.package.entitlement_plan
    if not plan:
        return
    if order.company_id:
        CompanySubscription.objects.get_or_create(
            company=order.company, plan=plan,
            defaults={"status": "active"},
        )
    else:
        UserSubscription.objects.get_or_create(
            user=order.user, plan=plan,
            defaults={"status": "active"},
        )

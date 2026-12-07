"""
P09 (AUDIT 12.4): what a verified provider webhook does to a payment, whatever order the events arrive in.

  paid      -> complete the order (once). After a failed event it reopens the payment first (the provider is the
               authority). A cancelled or refunded order is NOT completed: the money is logged for a refund review.
  failed    -> fail an open payment. A failed event after a paid one is ignored (paid wins).
  refunded  -> refund an already-paid payment without calling the provider again. If the payment is not paid yet,
               a marker is written and the refund is applied right after the paid event arrives.

Duplicates are harmless: the order is completed once (mark_order_paid is idempotent) and a payment that is
already refunded is not refunded twice. Amount and currency are checked on a paid event.
"""
from __future__ import annotations

from django.db import transaction as db_transaction

from . import addons, funnel, services
from .models import FinancialAuditLog, Order, Payment

PAID = ("paid", "succeeded")
OPEN = (Payment.Status.CREATED, Payment.Status.PENDING, Payment.Status.PROCESSING)
REFUND_BEFORE_PAID = "payment.refund_before_paid"
EARLY_REFUND_REASON = "refunded at the provider before payment was confirmed"


def amount_mismatch(event: dict, payment: Payment) -> str:
    """Non-empty when the reported amount or currency differs from the stored payment."""
    amount, currency = event.get("amount"), event.get("currency")
    if event.get("status") in PAID and (amount is None or not currency):
        return "paid event without amount or currency: not trusted"
    if amount is not None and int(amount) != int(payment.amount):
        return f"amount mismatch: webhook={amount} payment={payment.amount}"
    if currency and currency.upper() != (payment.currency or "").upper():
        return f"currency mismatch: webhook={currency} payment={payment.currency}"
    return ""


def _late_for_closed_order(payment: Payment, order: Order) -> None:
    from apps.core.admin_notifications import raise_notification

    FinancialAuditLog.objects.create(
        action="payment.late_for_closed_order", entity_type="Payment", entity_ref=payment.reference,
        context={"order": order.reference, "order_status": order.status, "amount": payment.amount})
    raise_notification(
        category="payments", severity="critical", title="Payment received for a closed order",
        body=f"Order {order.reference} is {order.status}; the provider reports it paid. Review and refund.",
        dedupe_key=f"payments:late:{order.reference}", entity_ref=order.reference)


def _apply_paid(event: dict, payment: Payment) -> tuple[str, str]:
    mismatch = amount_mismatch(event, payment)
    if mismatch:
        return "mismatch", mismatch
    order = payment.order
    if order.status in (Order.Status.CANCELLED, Order.Status.REFUNDED):
        _late_for_closed_order(payment, order)
        return "closed", f"order is {order.status}"
    if payment.status == Payment.Status.FAILED:
        payment.status = Payment.Status.PENDING
        payment.save(update_fields=["status", "updated_at"])
        FinancialAuditLog.objects.create(
            action="payment.reopened", entity_type="Payment", entity_ref=payment.reference,
            context={"reason": "provider reported paid after failed"})
    services.mark_order_paid(order=order, payment=payment)
    addons.fulfil_safely(order)
    funnel.on_paid(order)
    marker = FinancialAuditLog.objects.filter(action=REFUND_BEFORE_PAID, entity_ref=payment.reference).first()
    if marker and payment.status == Payment.Status.SUCCEEDED \
            and not payment.refunds.filter(reason=EARLY_REFUND_REASON).exists():  # a repeated paid event adds none
        early = (marker.context or {}).get("amount")  # what the early refund event carried; None means all of it
        services.refund_payment(payment=payment, amount=int(early) if early is not None else None,
                                reason=EARLY_REFUND_REASON, provider_already_refunded=True)
    return "processed", ""


def _apply_failed(payment: Payment) -> tuple[str, str]:
    if payment.status in OPEN:
        payment.status = Payment.Status.FAILED
        payment.save(update_fields=["status", "updated_at"])
        order = payment.order
        if order.status in (Order.Status.CREATED, Order.Status.PENDING) and not order.payments.filter(
                status__in=OPEN).exists():
            order.status = Order.Status.FAILED
            order.save(update_fields=["status", "updated_at"])
    return "processed", ""


def _is_echo(payment: Payment, refund_id: str, amount) -> bool:
    """True when the event reports a refund we already hold (our own refund echoed back by the gateway).

    By the gateway's refund id when the event has one; otherwise by an equal-amount PROCESSING/SUCCEEDED refund
    of the same payment (a second identical partial refund made at the gateway itself is then not re-booked).
    """
    from .models import Refund

    if refund_id:
        return Refund.objects.filter(provider=payment.provider or "", provider_refund_id=refund_id).exists()
    if amount is None:
        return False
    return Refund.objects.filter(payment=payment, amount=int(amount),
                                 status__in=[Refund.Status.PROCESSING, Refund.Status.SUCCEEDED]).exists()


def _apply_refunded(event: dict, payment: Payment) -> tuple[str, str]:
    if payment.status == Payment.Status.SUCCEEDED:
        amount = event.get("amount")
        refund_id = event.get("refund_id") or ""
        if _is_echo(payment, refund_id, amount):
            return "ignored", "refund already recorded"
        try:
            services.refund_payment(payment=payment, amount=int(amount) if amount is not None else None,
                                    reason="refunded at the provider", provider_already_refunded=True,
                                    provider_refund_id=refund_id)
        except ValueError as e:
            # More than is left to refund: a retry cannot fix it, so acknowledge (200) and leave it for review.
            FinancialAuditLog.objects.create(
                action="refund.webhook_mismatch", entity_type="Payment", entity_ref=payment.reference,
                context={"amount": amount, "error": str(e)})
            return "closed", f"refund event not applied: {e}"
    elif payment.status in OPEN or payment.status == Payment.Status.FAILED:
        FinancialAuditLog.objects.get_or_create(
            action=REFUND_BEFORE_PAID, entity_type="Payment", entity_ref=payment.reference,
            defaults={"context": {"amount": event.get("amount")}})
    return "processed", ""


@db_transaction.atomic
def apply(event: dict, payment: Payment) -> tuple[str, str]:
    """(outcome, detail). Outcome: processed, mismatch, closed or ignored.

    The payment and its order are locked first and re-read, so two deliveries for one payment (a repeated event
    or a paid event racing a refund event) run one after the other and each sees the other's result.
    """
    payment = Payment.objects.select_for_update().get(pk=payment.pk)
    Order.objects.select_for_update().get(pk=payment.order_id)
    payment = Payment.objects.select_related("order").get(pk=payment.pk)
    status = event.get("status")
    if status in PAID:
        return _apply_paid(event, payment)
    if status == "failed":
        return _apply_failed(payment)
    if status == "refunded":
        return _apply_refunded(event, payment)
    return "ignored", ""

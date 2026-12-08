"""
MPGS P2a: confirm an order with the gateway. Retrieve Order is the only proof.
The browser's resultIndicator is only a pre-check, never proof. The notification
receiver (mpgs_webhook.py) calls confirm_order; the Return page will too.

Review state (no migration): a captured payment that does not match is moved to
Payment.Status.PROCESSING and a FinancialAuditLog "payment.review" is written.
The session view refuses new sessions while a PROCESSING payment exists.
Provider errors (ProviderError) are not caught: the caller maps them to 502.
"""
from __future__ import annotations

import hmac
import logging
from decimal import Decimal, InvalidOperation

from django.db import transaction

from . import addons, card_retry, funnel, invoices
from .models import FinancialAuditLog, Order, Payment
from .providers.mpgs_operations import retrieve_order
from .references import is_own_order_id
from .services import mark_order_paid

log = logging.getLogger(__name__)
PROVIDER = "alexbank"

PAID = "paid"
ALREADY_PAID = "already_paid"
REVIEW = "review"
NOT_PAID = "not_paid"
REFUSED = "refused"
NOT_FOUND = "not_found"

_OPEN = (Payment.Status.CREATED, Payment.Status.PENDING)


def _minor(amount: str):
    """Gateway decimal string to minor units; None if not a whole number."""
    try:
        d = Decimal(str(amount)) * 100
    except (InvalidOperation, ValueError):
        return None
    if not d.is_finite() or d != d.to_integral_value():
        return None
    return int(d)


def _indicators(payment) -> list:
    out = []
    for p in payment.attempts.values_list("response_payload", flat=True):
        v = p.get("successIndicator") if isinstance(p, dict) else None
        if v:
            out.append(str(v))
    return out


def _to_review(order, payment, problems, gw) -> None:
    payment.status = Payment.Status.PROCESSING
    payment.save(update_fields=["status", "updated_at"])
    ctx = {"order": order.reference, "problems": problems,
           "expected_amount": payment.amount, "expected_currency": payment.currency,
           "gateway_amount": gw.total_captured_amount, "gateway_currency": gw.currency}
    FinancialAuditLog.objects.create(
        action="payment.review", entity_type="Payment",
        entity_ref=payment.reference, context=ctx)
    log.error("MPGS payment needs review: %s", ctx)


def confirm_order(order_reference, result_indicator=None) -> str:
    """Returns one of PAID, ALREADY_PAID, REVIEW, NOT_PAID, REFUSED, NOT_FOUND."""
    if not is_own_order_id(order_reference):
        return NOT_FOUND
    order = Order.objects.filter(reference=order_reference).first()
    if order is None:
        return NOT_FOUND
    if order.status == Order.Status.PAID:
        return ALREADY_PAID
    payment = (Payment.objects.filter(order=order, provider=PROVIDER,
                                      provider_reference=order.reference)
               .exclude(status__in=[Payment.Status.CANCELLED, Payment.Status.FAILED])
               .order_by("-created_at").first())
    if payment is None:
        return NOT_FOUND
    if payment.status not in _OPEN:
        return REVIEW if payment.status == Payment.Status.PROCESSING else REFUSED

    if result_indicator is not None:
        given = result_indicator if isinstance(result_indicator, str) else ""
        if not given or not any(
                hmac.compare_digest(given.encode(), k.encode())
                for k in _indicators(payment)):
            log.warning("MPGS resultIndicator mismatch for order %s", order.reference)
            return REFUSED

    gw = retrieve_order(order.reference)  # the only proof; no DB lock held

    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=order.pk)
        if order.status == Order.Status.PAID:
            return ALREADY_PAID
        payment = Payment.objects.select_for_update().get(pk=payment.pk)
        if payment.status not in _OPEN:
            return REVIEW if payment.status == Payment.Status.PROCESSING else REFUSED
        if gw.result != "SUCCESS" or gw.status != "CAPTURED":
            return NOT_PAID
        problems = []
        if gw.order_id != order.reference:
            problems.append("order id")
        if gw.currency != payment.currency or order.currency != payment.currency:
            problems.append("currency")
        if _minor(gw.total_captured_amount) != payment.amount:
            problems.append("captured amount")
        if order.total != payment.amount:
            problems.append("order total changed after session")
        if order.status not in (Order.Status.CREATED, Order.Status.PENDING):
            problems.append("order status")
        if problems:
            _to_review(order, payment, problems, gw)
            return REVIEW
        mark_order_paid(order=order, payment=payment)
        # VAT line and receipt email after the payment is committed; never undo a verified payment.
        transaction.on_commit(lambda: addons.fulfil_safely(order))
        transaction.on_commit(lambda: invoices.finalize_paid_order(order))
        transaction.on_commit(lambda: funnel.on_paid(order))
        # Saved card token, only if the gateway returned one for this verified payment (none today; see card_retry).
        transaction.on_commit(lambda: card_retry.capture_safely(order, payment, gw, PROVIDER))
        return PAID

"""Card retry for failed renewals: saved payment method by gateway TOKEN only (no card data).

Capture: after a payment is VERIFIED paid, `capture_safely` asks the provider whether its result carried a reusable
token (`PaymentMethodToken`). Providers that cannot do this return None, and then nothing is saved. Today the MPGS
(alexbank) code has no agreement/token step, so nothing is captured until that step is wired and the provider's
`saved_method_from_result` returns the token.

Charge: `charge_attempt` is called by dunning.run only when PAYMENTS_ENABLED is true and the `dunning` switch is on.
It makes at most ONE charge per DunningAttempt (idempotency key stored on the attempt before the call). The result is
never trusted: the provider is asked to verify, and entitlement is granted only through services.mark_order_paid.
"""
from __future__ import annotations

import logging

from django.db import transaction
from django.utils import timezone

from . import addons, funnel, invoices
from .models import (DunningAttempt, FinancialAuditLog, Order, Payment, PaymentAttempt, PaymentMethodToken,
                     Subscription)
from .providers.base import ProviderError, get_provider
from .services import OrderClosed, create_order, mark_order_paid

log = logging.getLogger(__name__)

SUCCEEDED, FAILED, PENDING, STARTED = "succeeded", "failed", "pending", "started"
IN_DOUBT = (STARTED, PENDING)  # a charge may have gone through: never charge this subscription again until a human looks


def capture_after_verified(order: Order, payment: Payment, gateway_result, provider_name: str):
    """Save the gateway token of a verified, paid order. Returns the token row or None."""
    if order.status != Order.Status.PAID:
        return None
    info = get_provider(provider_name).saved_method_from_result(gateway_result)
    if not info or not str(info.get("token") or "").strip():
        return None
    if PaymentMethodToken.objects.filter(source_order=order).exists():
        return None  # same verified order is never captured twice
    tok = PaymentMethodToken.objects.create(
        user=order.user, company=order.company, provider=provider_name, token_ref=str(info["token"]).strip(),
        brand=str(info.get("brand") or "")[:20], last4=str(info.get("last4") or "")[-4:],
        expiry_month=info.get("expiry_month"), expiry_year=info.get("expiry_year"), source_order=order)
    FinancialAuditLog.objects.create(action="payment_method.saved", entity_type="PaymentMethodToken",
                                     entity_ref=str(tok.pk), context={"order": order.reference, "provider": provider_name})
    return tok


def capture_safely(order, payment, gateway_result, provider_name) -> None:
    """Never lets a token problem undo or hide a verified payment."""
    try:
        capture_after_verified(order, payment, gateway_result, provider_name)
    except Exception:  # noqa: BLE001
        log.exception("saved payment method capture failed for %s", getattr(order, "reference", "?"))


def _expired(tok: PaymentMethodToken, now) -> bool:
    if tok.expiry_year is None or tok.expiry_month is None:
        return False
    return (tok.expiry_year, tok.expiry_month) < (now.year, now.month)


def token_for(sub: Subscription, now=None) -> PaymentMethodToken | None:
    """The newest active, unexpired token of the subscription's owner."""
    now = now or timezone.now()
    try:
        owner = int(sub.subject_id)
    except (TypeError, ValueError):
        return None
    qs = PaymentMethodToken.objects.filter(revoked_at__isnull=True).select_related("user", "company")
    qs = qs.filter(company_id=owner) if sub.subject_type == "company" else qs.filter(user_id=owner, company__isnull=True)
    return next((t for t in qs.order_by("-created_at") if not _expired(t, now)), None)


def _record(att: DunningAttempt, result: str, note: str, order=None) -> str:
    att.charge_result, att.charge_note = result, note[:300]
    if order is not None:
        att.charge_order = order
    att.save(update_fields=["charge_result", "charge_note", "charge_order", "updated_at"])
    FinancialAuditLog.objects.create(
        action=f"dunning.charge_{result}", entity_type="Subscription", entity_ref=str(att.subscription_id),
        context={"step": att.step, "attempt": str(att.pk), "note": note[:200],
                 "order": order.reference if order is not None else ""})
    return result


def _fail(order: Order, payment: Payment) -> None:
    if payment.can_transition_to(Payment.Status.FAILED):
        payment.status = Payment.Status.FAILED
        payment.save(update_fields=["status", "updated_at"])
    order.status = Order.Status.FAILED
    order.save(update_fields=["status", "updated_at"])


def charge_attempt(att: DunningAttempt, now=None) -> str:
    """Try the saved card once for this dunning step. Returns "" (no token or nothing to do), or the stored
    charge_result: succeeded / failed / pending / started. Idempotent: a step that has a result is never charged again."""
    now = now or timezone.now()
    if att.charge_result:
        return att.charge_result
    sub = att.subscription
    tok = token_for(sub, now)
    if tok is None:
        return ""
    with transaction.atomic():
        att = DunningAttempt.objects.select_for_update().get(pk=att.pk)
        if att.charge_result:
            return att.charge_result
        if DunningAttempt.objects.filter(subscription=sub, charge_result__in=IN_DOUBT).exclude(pk=att.pk).exists():
            return _record(att, FAILED, "An earlier charge is still unconfirmed, so no new charge was made")
        price = sub.price
        package = price.package if price is not None else None
        if package is None:
            return _record(att, FAILED, "The subscription has no priced package to renew")
        order = create_order(user=tok.user, package=package, company=tok.company)
        if order.total <= 0:
            return _record(att, FAILED, "Nothing to charge", order)
        key = f"dunning-{att.pk}"
        order.status = Order.Status.PENDING
        order.save(update_fields=["status", "updated_at"])
        payment = Payment.objects.create(platform_code=order.platform_code, order=order, amount=order.total,
                                         currency=order.currency, status=Payment.Status.PENDING,
                                         provider=tok.provider)
        att.idempotency_key = key
        att.charge_result, att.charge_order = STARTED, order
        att.save(update_fields=["idempotency_key", "charge_result", "charge_order", "updated_at"])
    # The provider call is outside the lock; "started" is already saved, so a crash can never cause a second charge.
    provider = get_provider(tok.provider)
    try:
        res = provider.charge_saved_method(token=tok.token_ref, amount=order.total, currency=order.currency,
                                           reference=order.reference, idempotency_key=key,
                                           metadata={"dunning_attempt": str(att.pk)})
    except ProviderError as e:
        PaymentAttempt.objects.create(payment=payment, provider=tok.provider, succeeded=False, error=str(e)[:500],
                                      request_payload={"idempotency_key": key})
        _fail(order, payment)
        return _record(att, FAILED, f"Charge refused: {e}", order)
    PaymentAttempt.objects.create(payment=payment, provider=tok.provider, succeeded=bool(res.ok), error=res.error[:500],
                                  request_payload={"idempotency_key": key},
                                  response_payload={"status": res.status, "provider_reference": res.provider_reference})
    if not res.ok:
        _fail(order, payment)
        return _record(att, FAILED, res.error or f"Charge not accepted ({res.status})", order)
    ref = res.provider_reference or order.reference
    payment.provider_reference = ref
    payment.save(update_fields=["provider_reference", "updated_at"])
    try:
        verified = provider.verify_payment(ref)
    except ProviderError as e:
        return _record(att, PENDING, f"Charge sent, verification failed: {e}", order)
    if not verified.ok:
        _fail(order, payment)
        return _record(att, FAILED, f"Gateway did not confirm payment ({verified.status})", order)
    try:
        with transaction.atomic():
            mark_order_paid(order=order, payment=payment)
            transaction.on_commit(lambda: addons.fulfil_safely(order))
            transaction.on_commit(lambda: invoices.finalize_paid_order(order))
            transaction.on_commit(lambda: funnel.on_paid(order))
    except OrderClosed as e:
        return _record(att, PENDING, f"Paid at the gateway but the order is closed: {e}", order)
    return _record(att, SUCCEEDED, "Renewal charged to the saved card and verified", order)

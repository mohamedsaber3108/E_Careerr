"""Server-side funnel events for checkout (spec 08 task 2, R2.2: checkout_start, payment_success).

They listen to the Order model so the payments code stays untouched. Events carry no amount, no order
reference and no payment data: only who and what kind. Emitting never breaks the payment path.
"""
from __future__ import annotations

import logging

from django.db.models.signals import post_save, pre_save

logger = logging.getLogger(__name__)
CHECKOUT_STARTED = "checkout_started"
PAYMENT_SUCCEEDED = "payment_succeeded"


def _emit(name, order):
    from apps.events.emitter import emit

    try:
        emit(event_type=name, category="payment", user=order.user, target_type="package",
             target_id=str(order.package_id), data={"platform": order.platform_code})
    except Exception:
        logger.exception("analytics event %s failed", name)


def _remember_status(sender, instance, **kwargs):
    old = None
    if instance.pk:
        old = sender.objects.filter(pk=instance.pk).values_list("status", flat=True).first()
    instance._analytics_prev_status = old


def _order_saved(sender, instance, created, **kwargs):
    if created:
        _emit(CHECKOUT_STARTED, instance)
    if instance.status == "paid" and getattr(instance, "_analytics_prev_status", None) != "paid":
        _emit(PAYMENT_SUCCEEDED, instance)


def connect():
    from apps.payments.models import Order

    pre_save.connect(_remember_status, sender=Order, dispatch_uid="analytics_order_prev_status")
    post_save.connect(_order_saved, sender=Order, dispatch_uid="analytics_order_events")

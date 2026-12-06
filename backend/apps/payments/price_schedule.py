"""
Price versions with an effective date.

A staff member proposes a price with an optional `effective_at`. It needs a second approver, as every price does.
After approval:
- no date, or a date that has passed: the price goes live at once (the old one is switched off);
- a future date: it is only marked approved (`approved_at`). The OLD price keeps showing and applying until the
  date. `activate_due` (every few minutes, from beat) then switches it on.

An existing subscription keeps its own price until it renews. Activation never rewrites a subscription;
`renewal_price` is what a renewal reads: the subscriber keeps their price when the new version is grandfathered
(the default), and moves to the new one when the staff member switched grandfathering off.
"""
from __future__ import annotations

from celery import shared_task
from django.db import transaction
from django.utils import timezone

from apps.core.audit import record
from apps.core.task_locks import single_instance

from .models import Package, PlanPrice, Subscription


def activate_price(price_id: int, now=None) -> dict:
    """Switch one approved price version on and the previous one off. Caller holds the transaction."""
    now = now or timezone.now()
    price = PlanPrice.objects.select_for_update().select_related("package", "plan").get(pk=price_id)
    PlanPrice.objects.filter(plan_id=price.plan_id, interval=price.interval, is_active=True).exclude(pk=price.pk) \
        .update(is_active=False, valid_to=now)
    price.is_active, price.valid_from, price.valid_to = True, now, None
    price.save()
    if price.package_id:  # the SKU checkout sells
        Package.objects.filter(pk=price.package_id).update(price_amount=price.amount)
    return {"price": price.pk, "plan": price.plan.slug, "interval": price.interval, "amount": price.amount}


def approve_price(price_id: int, now=None) -> dict:
    """What the approval of a price does: go live now, or wait for its effective date."""
    now = now or timezone.now()
    price = PlanPrice.objects.select_for_update().get(pk=price_id)
    if price.valid_from > now:
        price.approved_at = now
        price.save(update_fields=["approved_at", "updated_at"])
        return {"price": price.pk, "scheduled_for": price.valid_from.isoformat()}
    price.approved_at = now
    price.save(update_fields=["approved_at", "updated_at"])
    return activate_price(price_id, now)


def activate_due(now=None) -> int:
    """Switch on every approved price whose date has come. Safe to run any number of times."""
    now = now or timezone.now()
    done = 0
    due = PlanPrice.objects.filter(approved_at__isnull=False, is_active=False, valid_from__lte=now) \
        .order_by("valid_from", "version")
    for p in list(due):
        with transaction.atomic():
            fresh = PlanPrice.objects.select_for_update().get(pk=p.pk)
            newer_live = PlanPrice.objects.filter(plan_id=fresh.plan_id, interval=fresh.interval, is_active=True,
                                                  version__gt=fresh.version).exists()
            if fresh.is_active or newer_live:
                continue  # already on, or a later version took over
            info = activate_price(fresh.pk, now)
            record(action="pricing.price.activate_scheduled", target=f"plan:{info['plan']} {info['interval']}",
                   result="allowed", reason="effective date reached",
                   after={"version": fresh.version, "amount": fresh.amount})
            done += 1
    return done


def renewal_price(subscription: Subscription) -> PlanPrice | None:
    """The price version a renewal of this subscription charges."""
    own = subscription.price
    interval = own.interval if own else None
    live = PlanPrice.objects.filter(plan_id=subscription.plan_id, is_active=True)
    if interval:
        live = live.filter(interval=interval)
    latest = live.order_by("-version").first()
    if own is None or latest is None or latest.pk == own.pk:
        return own or latest
    return own if latest.grandfather_existing else latest


@shared_task(name="apps.payments.price_schedule.activate_due_prices")
@single_instance("payments.activate_due_prices", ttl=300)
def activate_due_prices() -> int:
    return activate_due()

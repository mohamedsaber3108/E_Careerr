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

import logging
import uuid

from celery import shared_task
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.audit import record
from apps.core.task_locks import single_instance

from .models import Package, PlanPrice, Subscription

log = logging.getLogger(__name__)


def live_prices(prices, now=None):
    """Only approved and currently effective versions: switched on, started, not ended. A scheduled price is not."""
    from django.db.models import Q

    now = now or timezone.now()
    return prices.filter(is_active=True, valid_from__lte=now).filter(Q(valid_to__isnull=True) | Q(valid_to__gt=now))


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
    from . import catalogue_cache

    catalogue_cache.invalidate()  # the queryset updates above send no signal
    return {"price": price.pk, "plan": price.plan.slug, "interval": price.interval, "amount": price.amount}


def approve_price(price_id: int, now=None) -> dict:
    """What the approval of a price does: go live now, or wait for its effective date."""
    now = now or timezone.now()
    price = PlanPrice.objects.select_for_update().get(pk=price_id)
    if price.valid_from > now:
        price.approved_at = now
        price.save(update_fields=["approved_at", "updated_at"])
        from . import catalogue_cache

        catalogue_cache.invalidate()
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


def checkout_price(user, package: Package) -> int:
    """What checkout charges for `package`: the renewal price when the buyer (or their company) already has a live
    subscription on the same plan and interval, else the package's current price. Grandfathering lives here."""
    default = int(package.price_amount)
    sold = PlanPrice.objects.filter(package=package).order_by("-version").first()
    if sold is None or user is None:
        return default
    subject = Q(subject_type="user", subject_id=str(user.pk))
    company = getattr(getattr(user, "employer_profile", None), "company", None)
    if company is not None:
        subject |= Q(subject_type="company", subject_id=str(company.pk))
    now = timezone.now()
    sub = (Subscription.objects.filter(subject, plan_id=sold.plan_id, status__in=("active", "trial", "past_due"))
           .filter(Q(current_period_end__isnull=True) | Q(current_period_end__gt=now))
           .select_related("price").order_by("-current_period_start").first())
    if sub is None:
        return default
    renewal = renewal_price(sub)
    if renewal is None or renewal.interval != sold.interval or renewal.currency != package.currency:
        return default
    return int(renewal.amount)


LOCK_KEY = "lock:payments:activate_due_prices"
LOCK_TTL = 300  # seconds: longer than a run, short enough that a dead worker does not block the next beat


@shared_task(name="apps.payments.price_schedule.activate_due_prices")
@single_instance("payments.activate_due_prices", ttl=300)
def activate_due_prices() -> int:
    """Beat runs this every 5 minutes. A second run that starts while the first is still going does nothing.

    Lock: `cache.add` with a TTL (atomic on Redis and locmem). `apps.core.task_locks.single_instance` does not exist
    on this branch; swap this block for it at integration. The work itself is idempotent, so a lock that expired
    early costs nothing but a repeat pass.
    """
    token = uuid.uuid4().hex
    if not cache.add(LOCK_KEY, token, LOCK_TTL):
        log.info("activate_due_prices skipped: another run holds the lock")
        return 0
    try:
        return activate_due()
    finally:
        if cache.get(LOCK_KEY) == token:  # never release a lock that expired and was taken by someone else
            cache.delete(LOCK_KEY)

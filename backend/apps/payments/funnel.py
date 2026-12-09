"""
P09: payment funnel events written by the server (taxonomy.SERVER_EVENTS).

    pricing_viewed (browser) -> checkout_started -> payment_verified -> entitlement_activated

Each emit is skipped unless the buyer's latest saved cookie choice grants the analytics purpose, carries only
registered scalar properties (no email, no card data), and never raises: tracking must not affect a payment.
"""
from __future__ import annotations

import logging

from apps.analytics.taxonomy import SERVER_EVENTS
from apps.legal.consent_purposes import ANALYTICS

log = logging.getLogger(__name__)


def _consented(user) -> bool:
    from apps.legal.models import CookieConsent

    latest = CookieConsent.objects.filter(user=user).order_by("-created_at").first()
    return bool(latest and (latest.categories or {}).get(ANALYTICS) is True)


def emit_funnel(name: str, user, **props) -> bool:
    """Write one funnel event. True when it was stored."""
    try:
        spec = SERVER_EVENTS[name]
        if user is None or not getattr(user, "is_authenticated", False) or not _consented(user):
            return False
        allowed = spec.required | spec.optional
        data = {k: v for k, v in props.items() if k in allowed and isinstance(v, (str, int, float, bool))}
        if not spec.required <= data.keys():
            return False
        from apps.events.emitter import emit_sync

        emit_sync(event_type=name, category=spec.category, user=user, target_type="package",
                  target_id=str(data.get(spec.target_key, ""))[:100], data=data,
                  consent_purpose=ANALYTICS)
        return True
    except Exception:  # noqa: BLE001
        log.exception("funnel event %s failed", name)
        return False


def checkout_started(order, provider: str = "", kind: str = "plan") -> bool:
    return emit_funnel("checkout_started", order.user, package=order.package.slug, amount=int(order.total),
                       currency=order.currency, provider=provider, kind=kind)


def on_paid(order) -> None:
    """After a verified payment: payment_verified, then entitlement_activated when something was switched on."""
    from .models import AddonPurchase, Subscription

    emit_funnel("payment_verified", order.user, package=order.package.slug, amount=int(order.total),
                currency=order.currency, provider="alexbank" if order.payments.filter(provider="alexbank").exists() else "")
    if AddonPurchase.objects.filter(order=order).exists():
        kind = "addon"
    elif Subscription.objects.filter(order=order).exists() or order.package.entitlement_plan_id:
        kind = "plan"
    else:
        return
    emit_funnel("entitlement_activated", order.user, package=order.package.slug, kind=kind)

"""
P09 (spec 07 task 3 req 3.3): buy an add-on. Order -> payment -> entitlement.

An add-on is a Package whose slug has a definition in the PricingSetting `addons`:
    {"<package slug>": {"grants": {"voice_interviews": 5}, "duration_days": 30}}
`grants` is {feature key: extra amount}; `duration_days` is optional (no expiry when missing).
The entitlement engine already adds live AddonPurchase rows to a limit feature (entitlements.resolve).

  create_addon_order()  validates the package and creates the Order (pay it through the MPGS session view).
  fulfil()              after a VERIFIED payment: one AddonPurchase per order (idempotent).

Nothing here marks an order paid; fulfilment is called only from the verified MPGS confirm step.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from . import services
from .models import AddonPurchase, Order, Package, PricingSetting

log = logging.getLogger(__name__)
ADDON_FLAG = "addon_checkout"


class AddonError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def definition(package: Package) -> dict | None:
    # P02's AddonSpec (reverse name `addon_spec`) is the source of truth once it exists; the setting is the fallback.
    spec = getattr(package, "addon_spec", None)
    if spec is not None:
        data = {"grants": spec.grants_json, "duration_days": spec.duration_days}
    else:
        row = PricingSetting.objects.filter(key="addons").first()
        data = (row.value_json or {}).get(package.slug) if row else None
    if not isinstance(data, dict):
        return None
    grants = data.get("grants")
    if not isinstance(grants, dict) or not grants:
        return None
    try:
        clean = {str(k): int(v) for k, v in grants.items() if int(v) > 0}
    except (TypeError, ValueError):
        return None
    if not clean:
        return None
    days = data.get("duration_days")
    return {"grants": clean, "duration_days": int(days) if isinstance(days, int) and days > 0 else None}


def _company_of(user):
    """The company the user may buy for (owner or admin), else None."""
    from .billing_access import billing_company

    return billing_company(user)


def create_addon_order(*, user, package_slug: str) -> Order:
    pkg = Package.objects.filter(slug=package_slug, is_active=True).first()
    if pkg is None:
        raise AddonError("unknown_addon")
    if definition(pkg) is None:
        raise AddonError("not_an_addon")
    company = _company_of(user) if pkg.audience == Package.Audience.EMPLOYER else None
    if pkg.audience == Package.Audience.EMPLOYER and company is None:
        raise AddonError("company_required")
    return services.create_order(user=user, package=pkg, company=company)


def fulfil(order: Order) -> AddonPurchase | None:
    """Grant the add-on for a PAID order. Safe to call twice. None when the order is not an add-on."""
    if order.status != Order.Status.PAID:
        return None
    existing = AddonPurchase.objects.filter(order=order).first()
    if existing is not None:
        return existing
    spec = definition(order.package)
    if spec is None:
        return None
    now = timezone.now()
    subject_type, subject_id = ("company", str(order.company_id)) if order.company_id else ("user", str(order.user_id))
    return AddonPurchase.objects.create(
        subject_type=subject_type, subject_id=subject_id, package=order.package, grants_json=spec["grants"],
        starts_at=now, expires_at=(now + timedelta(days=spec["duration_days"])) if spec["duration_days"] else None,
        order=order)


def fulfil_safely(order: Order) -> None:
    if not getattr(settings, "PAYMENTS_ENABLED", False):
        return
    try:
        fulfil(order)
    except Exception:  # noqa: BLE001 - a verified payment must never be undone by this
        log.exception("add-on fulfilment failed for %s", order.reference)

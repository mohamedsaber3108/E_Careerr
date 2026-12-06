"""
P02 follow-up: what a promotion does to each plan price, before an admin asks to switch it on.

For every affected plan price (latest version per plan and interval) it returns the list price, the discounted
price, the VAT inside or on top of it (from the `vat` pricing setting), and the share of list revenue kept.
There is no cost data in the catalogue, so "margin" here is net revenue after the discount against net list revenue.

`max_discount_percent` is a PricingSetting (default 50, created on first read, no migration). A percent promotion or
coupon above it cannot be switched on. Trials and free add-ons are time-limited gifts and are shown but not capped.
"""
from __future__ import annotations

from .catalogue_suggested import VAT_DEFAULT
from .models import Plan, PlanPrice, PricingSetting, Promotion

MAX_DISCOUNT_KEY = "max_discount_percent"
MAX_DISCOUNT_DEFAULT = 50


def max_discount_percent() -> int:
    row, _ = PricingSetting.objects.get_or_create(key=MAX_DISCOUNT_KEY, defaults={"value_json": {"percent": MAX_DISCOUNT_DEFAULT}})
    try:
        return int((row.value_json or {}).get("percent", MAX_DISCOUNT_DEFAULT))
    except (TypeError, ValueError):
        return MAX_DISCOUNT_DEFAULT


def _vat_for(audience: str) -> tuple[float, str]:
    value = PricingSetting.objects.filter(key="vat").values_list("value_json", flat=True).first() or {}
    value = {**VAT_DEFAULT, **value}
    mode = (value.get("audience_override") or {}).get(audience) or value.get("display_mode", "inclusive")
    return float(value.get("rate_percent", 14)), mode


def _split(gross_or_net: int, rate: float, mode: str) -> dict:
    """Return price shown to the customer, VAT amount and net (ex VAT), all in minor units."""
    if mode == "inclusive":
        net = round(gross_or_net / (1 + rate / 100))
        return {"shown": gross_or_net, "vat": gross_or_net - net, "net": net}
    vat = round(gross_or_net * rate / 100)
    return {"shown": gross_or_net, "vat": vat, "net": gross_or_net}


def discount_for(kind: str, value: int, list_price: int) -> int:
    if kind == "percent":
        return max(0, min(list_price, list_price * int(value) // 100))
    if kind == "fixed":
        return max(0, min(list_price, int(value)))
    return 0


def _latest_prices(plans) -> list[PlanPrice]:
    seen, out = set(), []
    for p in PlanPrice.objects.filter(plan__in=plans).select_related("plan").order_by("plan_id", "interval", "-version"):
        if (p.plan_id, p.interval) not in seen:
            seen.add((p.plan_id, p.interval))
            out.append(p)
    return out


def preview(promo: Promotion) -> dict:
    plans = Plan.objects.filter(is_active=True, is_custom=False)
    if promo.plan_id:
        plans = plans.filter(pk=promo.plan_id)
    elif promo.audience:
        plans = plans.filter(audience=promo.audience)
    rows = []
    for price in _latest_prices(plans):
        rate, mode = _vat_for(price.plan.audience)
        listed = _split(price.amount, rate, mode)
        if promo.kind in ("percent", "fixed"):
            cut = discount_for(promo.kind, promo.value, price.amount)
        elif promo.kind == "trial":
            cut = price.amount  # free during the trial days
        else:
            cut = 0
        after = _split(price.amount - cut, rate, mode)
        pct = round(cut * 100 / price.amount, 2) if price.amount else 0
        rows.append({
            "plan": price.plan.slug, "interval": price.interval, "version": price.version, "price_is_active": price.is_active,
            "list_price": price.amount, "discount_amount": cut, "discount_percent": pct,
            "discounted_price": after["shown"], "vat_amount": after["vat"], "vat_mode": mode, "vat_rate_percent": rate,
            "net_list": listed["net"], "net_after_discount": after["net"], "net_lost": listed["net"] - after["net"],
            "margin_kept_percent": round(after["net"] * 100 / listed["net"], 2) if listed["net"] else 0,
        })
    limit = max_discount_percent()
    capped = promo.kind in ("percent", "fixed")
    worst = max([r["discount_percent"] for r in rows], default=float(promo.value) if promo.kind == "percent" else 0)
    over = capped and worst > limit
    return {"code": promo.code, "kind": promo.kind, "value": promo.value, "months": promo.months,
            "max_discount_percent": limit, "worst_discount_percent": worst, "exceeds_max": bool(over),
            "rows": rows, "note": "" if rows else "No plan price to compare yet. Only the percent is checked."}


def activation_problem(kind: str, value: int, promo: Promotion | None = None) -> str | None:
    """A message when switching this on would break the discount cap, else None."""
    limit = max_discount_percent()
    if kind == "percent" and int(value) > limit:
        return f"Discount {int(value)}% is above the allowed maximum of {limit}%."
    if kind == "fixed" and promo is not None:
        worst = max([r["discount_percent"] for r in preview(promo)["rows"]], default=0)
        if worst > limit:
            return f"Discount {worst}% of a plan price is above the allowed maximum of {limit}%."
    return None

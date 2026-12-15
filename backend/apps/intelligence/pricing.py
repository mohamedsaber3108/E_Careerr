"""Spec 13 R3: model prices for routes.

One rule everywhere: a route's own cost fields win when they are set (an admin override); when both are 0 the route
reads the price in force from `AIModelPrice`. A route with neither has no price, and it cannot be made active.
"""
from __future__ import annotations

from decimal import Decimal

from django.utils import timezone

PER_1K = Decimal(1000)


def price_for(provider: str, model_id: str, on=None):
    """The AIModelPrice row in force for one model on a day (today by default), or None."""
    from .models import AIModelPrice

    day = on or timezone.localdate()
    return (AIModelPrice.objects.filter(provider=provider, model_id=model_id, effective_from__lte=day)
            .order_by("-effective_from").first())


def prices_in_force(on=None) -> dict:
    """{(provider, model_id): row in force} in one query, for pages that show many routes."""
    from .models import AIModelPrice

    day = on or timezone.localdate()
    out: dict = {}
    for row in AIModelPrice.objects.filter(effective_from__lte=day).order_by("provider", "model_id", "-effective_from"):
        out.setdefault((row.provider, row.model_id), row)
    return out


def route_costs(provider: str, model_id: str, cost_in_per_1k, cost_out_per_1k,
                table=None) -> tuple[Decimal, Decimal, str]:
    """(cost in per 1k, cost out per 1k, where it came from: 'route', 'catalogue' or 'none').

    `table` is an optional `prices_in_force()` result, so a caller with many routes runs one query.
    """
    cin, cout = Decimal(cost_in_per_1k or 0), Decimal(cost_out_per_1k or 0)
    if cin or cout:
        return cin, cout, "route"
    row = table.get((provider, model_id)) if table is not None else price_for(provider, model_id)
    if row is None:
        return Decimal(0), Decimal(0), "none"
    return row.input_per_1m / PER_1K, row.output_per_1m / PER_1K, "catalogue"


def has_price(provider: str, model_id: str, cost_in_per_1k, cost_out_per_1k) -> bool:
    return route_costs(provider, model_id, cost_in_per_1k, cost_out_per_1k)[2] != "none"


NO_PRICE_MESSAGE = ("This model has no price. Add it to the model price list, or enter the route's cost per 1000 "
                    "tokens, before you make the route active.")


def cache_costs(provider: str, model_id: str, table=None) -> tuple[Decimal, Decimal]:
    """Spec 13 R5: (cache read, cache write) per 1000 tokens from the price list; 0 where not listed."""
    row = table.get((provider, model_id)) if table is not None else price_for(provider, model_id)
    if row is None:
        return Decimal(0), Decimal(0)
    read = row.cache_read_per_1m / PER_1K if row.cache_read_per_1m is not None else Decimal(0)
    write = row.cache_write_per_1m / PER_1K if row.cache_write_per_1m is not None else Decimal(0)
    return read, write

"""Spec 13 R5: cost levers and measured savings over the last 30 days.

Savings are estimates from real AIUsage/AISemanticCacheHit rows and the model price list. They are never entered
by hand. Positive numbers are money avoided; negative prompt-cache figures are clamped to zero.
"""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.intelligence.pricing import prices_in_force, route_costs

BATCH_FEATURES = ("job_summary", "winback_draft")


def _money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.0001"))


def savings(days: int = 30) -> dict:
    from apps.intelligence.models import AIModelRoute, AISemanticCacheHit, AIUsage

    since = timezone.now() - timedelta(days=days)
    table = prices_in_force()
    usage = AIUsage.objects.filter(created_at__gte=since)
    out = {"prompt_cache": Decimal(0), "semantic_cache": Decimal(0), "auto_route": Decimal(0),
           "batch": Decimal(0), "max_tokens": Decimal(0)}

    # prompt cache: actual cache-token rows, compared with the full input price
    for row in (usage.filter(Q(cache_read_tokens__isnull=False) | Q(cache_write_tokens__isnull=False))
                .values("provider", "model_id")
                .annotate(read=Sum("cache_read_tokens"), write=Sum("cache_write_tokens"))):
        price = table.get((row["provider"], row["model_id"]))
        if price is None:
            continue
        full = price.input_per_1m / 1000
        read_price = (price.cache_read_per_1m / 1000 if price.cache_read_per_1m is not None else full / 10)
        write_price = (price.cache_write_per_1m / 1000 if price.cache_write_per_1m is not None
                       else full * Decimal("1.25"))
        saved = (Decimal(row["read"] or 0) * (full - read_price) / 1000
                 + Decimal(row["write"] or 0) * (full - write_price) / 1000)
        out["prompt_cache"] += max(saved, Decimal(0))

    out["semantic_cache"] = (AISemanticCacheHit.objects.filter(created_at__gte=since)
                             .aggregate(t=Sum("saved_usd"))["t"] or Decimal(0))

    # auto route: what the same tokens would have cost on the route auto-route would pick now
    import importlib

    resolve = importlib.import_module("apps.intelligence.gateway.resolve")

    for row in usage.values("task", "provider", "model_id").annotate(
            tin=Sum("tokens_in"), tout=Sum("tokens_out")):
        route = resolve.resolve(row["task"])
        if route is None or (route.cost_in_per_1k + route.cost_out_per_1k) <= 0:
            continue
        price = table.get((row["provider"], row["model_id"]))
        if price is None:
            continue
        actual = (Decimal(row["tin"] or 0) * price.input_per_1m / 1_000_000
                  + Decimal(row["tout"] or 0) * price.output_per_1m / 1_000_000)
        cheaper = (Decimal(row["tin"] or 0) * route.cost_in_per_1k / 1000
                   + Decimal(row["tout"] or 0) * route.cost_out_per_1k / 1000)
        out["auto_route"] += max(actual - cheaper, Decimal(0))

    # batch: actual discount on batch rows plus the potential on eligible live calls
    for row in usage.filter(source="batch").values("provider", "model_id").annotate(
            tin=Sum("tokens_in"), tout=Sum("tokens_out"), cost=Sum("cost_usd")):
        price = table.get((row["provider"], row["model_id"]))
        if price is None:
            continue
        full = (Decimal(row["tin"] or 0) * price.input_per_1m
                + Decimal(row["tout"] or 0) * price.output_per_1m) / 1_000_000
        out["batch"] += max(full - Decimal(row["cost"] or 0), Decimal(0))
    for row in usage.filter(feature__in=BATCH_FEATURES).exclude(source="batch").values(
            "provider", "model_id").annotate(tin=Sum("tokens_in"), tout=Sum("tokens_out")):
        price = table.get((row["provider"], row["model_id"]))
        if price is None or not price.batch_discount:
            continue
        full = (Decimal(row["tin"] or 0) * price.input_per_1m
                + Decimal(row["tout"] or 0) * price.output_per_1m) / 1_000_000
        out["batch"] += full * min(max(price.batch_discount, Decimal(0)), Decimal(1))

    # max tokens: output above the cap an admin set on the active route, priced per 1k
    for route in AIModelRoute.objects.filter(is_active=True, max_tokens__isnull=False).select_related("credential"):
        agg = usage.filter(task=route.task).aggregate(tout=Sum("tokens_out"), calls=Count("id"))
        if not agg["calls"]:
            continue
        _cin, cout, _src = route_costs(route.credential.provider, route.model_id,
                                       route.cost_in_per_1k, route.cost_out_per_1k, table)
        over = max(int(agg["tout"] or 0) - route.max_tokens * int(agg["calls"] or 0), 0)
        out["max_tokens"] += Decimal(over) * cout / 1000

    return {k: _money(v) for k, v in out.items()}

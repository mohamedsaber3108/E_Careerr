"""Spec 13 R5: cost levers and measured savings over the last 30 days.

Savings are estimates from real AIUsage/AISemanticCacheHit rows and the model price list. They are never entered
by hand. Positive numbers are money avoided; the semantic figure is net of the embedding calls.
"""
from __future__ import annotations

import importlib
from datetime import timedelta
from decimal import Decimal

from django.db.models import F, Q, Sum, Value
from django.db.models.functions import Greatest
from django.utils import timezone

from apps.intelligence.pricing import prices_in_force, route_costs

BATCH_FEATURES = ("job_summary", "winback_draft")


def _money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.0001"))


def max_token_savings(days: int = 30, table=None) -> dict:
    """Per-route USD estimate for output tokens above the route's cap in the last `days` days."""
    from apps.intelligence.models import AIModelRoute, AIUsage

    since = timezone.now() - timedelta(days=days)
    usage = AIUsage.objects.filter(created_at__gte=since)
    table = table if table is not None else prices_in_force()
    out = {}
    for route in AIModelRoute.objects.filter(is_active=True, max_tokens__isnull=False).select_related("credential"):
        over = usage.filter(task=route.task).aggregate(
            over=Sum(Greatest(F("tokens_out") - Value(route.max_tokens), Value(0))))["over"] or 0
        if not over:
            out[route.pk] = Decimal(0)
            continue
        _cin, cout, _src = route_costs(route.credential.provider, route.model_id,
                                       route.cost_in_per_1k, route.cost_out_per_1k, table)
        out[route.pk] = _money(Decimal(over) * cout / 1000)
    return out


def savings(days: int = 30) -> dict:
    from apps.intelligence.models import AISemanticCacheHit, AIUsage

    since = timezone.now() - timedelta(days=days)
    table = prices_in_force()
    usage = AIUsage.objects.filter(created_at__gte=since)
    out = {"prompt_cache": Decimal(0), "semantic_cache": Decimal(0), "auto_route": Decimal(0),
           "batch": Decimal(0), "batch_potential": Decimal(0), "max_tokens": Decimal(0)}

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

    # semantic cache: answer cost avoided, minus the embedding calls that made the hits possible
    hits = (AISemanticCacheHit.objects.filter(created_at__gte=since)
            .aggregate(t=Sum("saved_usd"))["t"] or Decimal(0))
    embedding_cost = usage.filter(feature="semantic_cache").aggregate(t=Sum("cost_usd"))["t"] or Decimal(0)
    out["semantic_cache"] = hits - embedding_cost

    # auto route: what the same text tokens would cost on the cheapest configured text route today
    resolve = importlib.import_module("apps.intelligence.gateway.resolve")
    cheapest = resolve.cheapest_text_route()
    if cheapest is not None:
        for row in usage.filter(task__in=("chat", "reasoning", "fast")).values(
                "task", "provider", "model_id").annotate(tin=Sum("tokens_in"), tout=Sum("tokens_out")):
            price = table.get((row["provider"], row["model_id"]))
            if price is None:
                continue
            actual = (Decimal(row["tin"] or 0) * price.input_per_1m / 1_000_000
                      + Decimal(row["tout"] or 0) * price.output_per_1m / 1_000_000)
            cheaper = (Decimal(row["tin"] or 0) * cheapest.cost_in_per_1k / 1000
                       + Decimal(row["tout"] or 0) * cheapest.cost_out_per_1k / 1000)
            out["auto_route"] += max(actual - cheaper, Decimal(0))
    from apps.core.flags import is_enabled

    if not is_enabled("ai_auto_route", default=False):
        # Nothing was saved while the lever is off: show the figure as what it could save.
        out["auto_route_potential"], out["auto_route"] = out["auto_route"], Decimal(0)

    # batch: realised discount on batch rows, and potential on eligible live calls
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
        out["batch_potential"] += full * min(max(price.batch_discount, Decimal(0)), Decimal(1))

    out["max_tokens"] = sum(max_token_savings(days=days, table=table).values(), Decimal(0))
    return {k: _money(v) for k, v in out.items()}

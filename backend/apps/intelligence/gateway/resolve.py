"""
Which route serves a task. The answer is kept in process memory for CACHE_SECONDS (60) so a change made in
the admin reaches every worker within a minute without a redeploy; saving clears this process at once.
The decrypted key lives only in this memory, never in the Django cache or in logs.
"""
from __future__ import annotations

import dataclasses
import threading
import time

from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .providers import ResolvedRoute

CACHE_SECONDS = 60
_lock = threading.Lock()
_cache: dict = {"at": 0.0, "enabled": False, "no_pii": False, "routes": {}}


def invalidate() -> None:
    with _lock:
        _cache["at"] = 0.0


def _to_resolved(route, depth: int = 0, table=None) -> ResolvedRoute | None:
    cred = route.credential
    if not cred.is_active:
        return None
    from apps.intelligence.pricing import cache_costs, route_costs

    fb = None
    if route.fallback_route_id and depth < 2:
        fb = _to_resolved(route.fallback_route, depth + 1, table)
    # Spec 13 R3: a route with cost 0 reads the price list, so usage and budgets count real money.
    cread, cwrite = cache_costs(cred.provider, route.model_id, table)
    cin, cout, _src = route_costs(cred.provider, route.model_id, route.cost_in_per_1k, route.cost_out_per_1k,
                                  table)
    return ResolvedRoute(
        provider=cred.provider, model_id=route.model_id, source="db", base_url=cred.base_url,
        api_key=cred.api_key or "", route_id=route.pk, task=route.task, temperature=route.temperature,
        max_tokens=route.max_tokens, timeout_s=route.timeout_s, retries=route.retries,
        cost_in_per_1k=cin, cost_out_per_1k=cout, cache_read_per_1k=cread, cache_write_per_1k=cwrite,
        fallback=fb,
    )


def _load() -> None:
    from apps.intelligence.models import AIGatewayConfig, AIModelRoute

    cfg = AIGatewayConfig.objects.first()
    routes: dict[str, ResolvedRoute] = {}
    if cfg and cfg.enabled:
        from apps.intelligence.pricing import prices_in_force

        table = prices_in_force()  # one query for every route's price
        qs = AIModelRoute.objects.select_related("credential", "fallback_route__credential").filter(is_active=True)
        for r in qs:
            resolved = _to_resolved(r, table=table)
            if resolved:
                routes[r.task] = resolved
        # Spec 13 R5 auto route: one cheapest configured text route serves chat/reasoning/fast.
        from apps.core.flags import is_enabled

        if is_enabled("ai_auto_route", default=False):
            priced = [r for t, r in routes.items()
                      if t in ("chat", "reasoning", "fast") and (r.cost_in_per_1k + r.cost_out_per_1k) > 0]
            if priced:
                cheapest = min(priced, key=lambda r: r.cost_in_per_1k + r.cost_out_per_1k)
                for t in ("chat", "reasoning", "fast"):
                    if t in routes:
                        base = routes[t]
                        # keep the task's own generation settings; only the provider/model/price changes
                        routes[t] = dataclasses.replace(
                            base, provider=cheapest.provider, model_id=cheapest.model_id,
                            source=cheapest.source, base_url=cheapest.base_url, api_key=cheapest.api_key,
                            cost_in_per_1k=cheapest.cost_in_per_1k, cost_out_per_1k=cheapest.cost_out_per_1k,
                            cache_read_per_1k=cheapest.cache_read_per_1k,
                            cache_write_per_1k=cheapest.cache_write_per_1k,
                        )
    _cache.update(at=time.monotonic(), enabled=bool(cfg and cfg.enabled),
                  no_pii=bool(cfg and cfg.no_pii_mode), routes=routes)


def enabled() -> bool:
    _ensure()
    return bool(_cache["enabled"])


def no_pii() -> bool:
    """SEC-24 no-PII mode (works with the gateway off too: the legacy Bedrock path is covered)."""
    _ensure()
    return bool(_cache["no_pii"])


def _ensure() -> None:
    with _lock:
        if time.monotonic() - _cache["at"] > CACHE_SECONDS:
            _load()


def resolve(task: str) -> ResolvedRoute | None:
    """The admin-chosen route for `task`, or None (then the caller uses the legacy Bedrock path)."""
    _ensure()
    return _cache["routes"].get(task)


def cheapest_text_route() -> ResolvedRoute | None:
    """The cheapest priced chat/reasoning/fast route, for the cost-lever estimate and auto route."""
    _ensure()
    priced = [r for t, r in _cache["routes"].items()
              if t in ("chat", "reasoning", "fast") and (r.cost_in_per_1k + r.cost_out_per_1k) > 0]
    return min(priced, key=lambda r: r.cost_in_per_1k + r.cost_out_per_1k) if priced else None


@receiver([post_save, post_delete], sender="intelligence.AIModelRoute")
@receiver([post_save, post_delete], sender="intelligence.AIProviderCredential")
@receiver([post_save, post_delete], sender="intelligence.AIGatewayConfig")
@receiver([post_save, post_delete], sender="intelligence.AIModelPrice")
def _changed(sender, **kwargs):
    invalidate()

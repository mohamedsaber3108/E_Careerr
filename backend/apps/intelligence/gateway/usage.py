"""Record one AI call. Never raises, never stores prompt text, answer text or a key."""
from __future__ import annotations

import logging
from decimal import Decimal

from django.core.cache import cache

logger = logging.getLogger(__name__)


def _counts(route, response, request) -> tuple[int, int, float, bool]:
    """Tokens and cost of one call: the provider's own numbers, else a per-script estimate (flagged).

    The estimate is used only when the call worked, returned text, and the provider reported no usage at all.
    """
    tin = getattr(response, "tokens_in", 0) or 0
    tout = getattr(response, "tokens_out", 0) or 0
    cost = getattr(response, "cost_usd", 0) or 0
    content = getattr(response, "content", "") or ""
    if tin or tout or not content:
        return tin, tout, cost, False
    from .tokens import estimate_tokens

    tin = estimate_tokens(f"{getattr(request, 'system_prompt', '') or ''}{getattr(request, 'prompt', '') or ''}")
    tout = estimate_tokens(content)
    if not cost:  # a priced route costs money even when the provider did not say how many tokens
        cost = float(route.cost_in_per_1k * Decimal(tin) / 1000 + route.cost_out_per_1k * Decimal(tout) / 1000)
    return tin, tout, cost, True


def _cache_tokens(response, key: str):
    """Spec 13 R5: the provider's own prompt-cache count, or None when it reported nothing."""
    meta = getattr(response, "metadata", None) or {}
    value = meta.get(key) if isinstance(meta, dict) else None
    try:
        return None if value is None else max(0, int(value))
    except (TypeError, ValueError):
        return None


def record(*, route, task: str, feature: str, user_id: int | None, response=None, error: str = "",
           staff_id: int | None = None, request=None, source: str | None = None) -> bool:
    try:
        from apps.intelligence.models import AIUsage

        tin, tout, cost, estimated = _counts(route, response, request)
        AIUsage.objects.create(
            task=task[:20], feature=(feature or "")[:60], user_id=user_id, staff_id=staff_id, provider=route.provider,
            source=(source or route.source)[:10], model_id=(route.model_id or "")[:200],
            tokens_in=tin, tokens_out=tout, tokens_estimated=estimated,
            cache_read_tokens=_cache_tokens(response, "cache_read_tokens"),
            cache_write_tokens=_cache_tokens(response, "cache_write_tokens"),
            cost_usd=Decimal(str(round(cost, 6))),
            latency_ms=getattr(response, "latency_ms", 0) or 0, ok=not error, error_class=error[:60],
        )
        try:
            if response is not None and (tin or tout):
                from .tokens import add_to_tally

                # the caller's own record of this request (Rashid daily cap); a failed call the
                # provider billed counts too
                add_to_tally(tin, tout, estimated)
            # the spend sums are cached for a few seconds; a successful paid call should move them
            if response is not None and cost:
                from .budget import _month_start

                cache.delete_many([f"ai:spend:{_month_start():%Y%m}:*", f"ai:spend:{_month_start():%Y%m}:{feature}"])
                if user_id:
                    from django.utils import timezone

                    now = timezone.now()
                    cache.delete(f"ai:spend:user:m:{now.replace(day=1):%Y%m%d}:{user_id}")
                    cache.delete(f"ai:spend:user:d:{now:%Y%m%d}:{user_id}")
        except Exception:
            logger.exception("ai_usage_post_record_failed")
        return True
    except Exception:
        logger.exception("ai_usage_record_failed")
        return False

"""Record one AI call. Never raises, never stores prompt text, answer text or a key."""
from __future__ import annotations

import logging
from decimal import Decimal

from django.core.cache import cache

logger = logging.getLogger(__name__)


def record(*, route, task: str, feature: str, user_id: int | None, response=None, error: str = "",
           staff_id: int | None = None) -> None:
    try:
        from apps.intelligence.models import AIUsage

        AIUsage.objects.create(
            task=task[:20], feature=(feature or "")[:60], user_id=user_id, staff_id=staff_id, provider=route.provider,
            source=route.source, model_id=(route.model_id or "")[:200],
            tokens_in=getattr(response, "tokens_in", 0) or 0, tokens_out=getattr(response, "tokens_out", 0) or 0,
            cost_usd=Decimal(str(round(getattr(response, "cost_usd", 0) or 0, 6))),
            latency_ms=getattr(response, "latency_ms", 0) or 0, ok=not error, error_class=error[:60],
        )
        # the spend sums are cached for a few seconds; a successful paid call should move them
        if response is not None and getattr(response, "cost_usd", 0):
            from .budget import _month_start

            cache.delete_many([f"ai:spend:{_month_start():%Y%m}:*", f"ai:spend:{_month_start():%Y%m}:{feature}"])
    except Exception:
        logger.exception("ai_usage_record_failed")

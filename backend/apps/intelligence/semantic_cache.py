"""Spec 13 R5: a per-user semantic answer cache.

No prompt is stored. Exact repeats use SHA-256; near repeats use an embedding and cosine similarity. The answer is
encrypted at rest and expires after 7 days. The embedding call itself goes through the gateway and its cost is
recorded, so the saving shown in the cost-lever panel is the answer cost avoided, not a made-up number.
"""
from __future__ import annotations

import hashlib
import math
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

MIN_CHARS = 400
SIMILARITY = 0.97
TTL_DAYS = 7
MAX_ENTRIES = 200


def enabled() -> bool:
    from apps.core.flags import is_enabled

    return is_enabled("ai_semantic_cache", default=False)


def _key(task: str, feature: str, prompt: str) -> str:
    return hashlib.sha256(f"{task}\n{feature}\n{prompt}".encode()).hexdigest()


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def _response(entry):
    from apps.intelligence.llm_plugin import LLMResponse

    return LLMResponse(content=entry.response, model=entry.model_id,
                       metadata={"semantic_cache": True, "cache_entry": str(entry.pk)})


def _hit(entry):
    from apps.intelligence.models import AISemanticCacheHit

    AISemanticCacheHit.objects.create(entry=entry, saved_usd=entry.cost_usd)
    return _response(entry)


def lookup(request, task: str, feature: str, user_id: int | None):
    """(cached response or None, embedding used or None). Never raises into the caller."""
    if not enabled() or not user_id or len(request.prompt or "") < MIN_CHARS:
        return None, None
    try:
        from apps.intelligence.models import AISemanticCacheEntry

        now = timezone.now()
        sha = _key(task, feature, request.prompt)
        exact = AISemanticCacheEntry.objects.filter(user_id=user_id, task=task, feature=feature,
                                                    prompt_sha256=sha, expires_at__gt=now).first()
        if exact is not None:
            return _hit(exact), None
        from apps.intelligence.gateway import embed

        vector = embed([request.prompt], feature="semantic_cache", user_id=user_id).embeddings[0]
        best, best_score = None, 0.0
        rows = AISemanticCacheEntry.objects.filter(user_id=user_id, task=task, feature=feature,
                                                   expires_at__gt=now).order_by("-created_at")[:MAX_ENTRIES]
        for entry in rows:
            score = _cosine(vector, entry.embedding)
            if score > best_score:
                best, best_score = entry, score
        if best is not None and best_score >= SIMILARITY:
            return _hit(best), vector
        return None, vector
    except Exception:
        return None, None


def store(request, task: str, feature: str, user_id: int | None, response, embedding=None) -> None:
    """Save a fresh answer for future semantic hits. Best effort: never fail the user's call."""
    if not enabled() or not user_id or len(request.prompt or "") < MIN_CHARS:
        return
    try:
        from apps.intelligence.models import AISemanticCacheEntry

        sha = _key(task, feature, request.prompt)
        if AISemanticCacheEntry.objects.filter(user_id=user_id, task=task, feature=feature,
                                               prompt_sha256=sha, expires_at__gt=timezone.now()).exists():
            return
        if embedding is None:
            from apps.intelligence.gateway import embed

            embedding = embed([request.prompt], feature="semantic_cache", user_id=user_id).embeddings[0]
        AISemanticCacheEntry.objects.create(
            user_id=user_id, task=task, feature=feature, prompt_sha256=sha, embedding=embedding,
            response=response.content, model_id=(response.model or "")[:200],
            cost_usd=Decimal(str(response.cost_usd or 0)),
            expires_at=timezone.now() + timedelta(days=TTL_DAYS),
        )
        old = AISemanticCacheEntry.objects.filter(user_id=user_id).order_by("-created_at")
        stale = list(old.values_list("pk", flat=True)[MAX_ENTRIES:])
        if stale:
            AISemanticCacheEntry.objects.filter(pk__in=stale).delete()
    except Exception:
        return

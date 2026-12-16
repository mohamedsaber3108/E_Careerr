"""Spec 13 R5: a per-user semantic answer cache.

No prompt is stored. Exact repeats use SHA-256 of the request shape; near repeats use an embedding and cosine
similarity, only for allow-listed features. Answers and embeddings are encrypted at rest and expire after 7 days.
The embedding call goes through the gateway and its cost is recorded, so the cost-lever panel can subtract it.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

MIN_CHARS = 400
SIMILARITY = 0.995
TTL_DAYS = 7
MAX_ENTRIES = 200
SEMANTIC_FEATURES = {"rashid_chat"}


def enabled() -> bool:
    from apps.core.flags import is_enabled

    return is_enabled("ai_semantic_cache", default=False)


def _shape_parts(request, task: str, feature: str) -> list[str]:
    return [task, feature, request.system_prompt or "", request.model or "", str(request.max_tokens),
            str(request.temperature), str(bool(request.json_mode)), request.operation or ""]


def _digest(parts: list[str]) -> str:
    """JSON encoding keeps field boundaries, so text with newlines cannot move content between fields."""
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def _shape(request, task: str, feature: str) -> str:
    """Every request field except the prompt. Near matches may only compare prompts inside the same shape."""
    return _digest(_shape_parts(request, task, feature))


def _key(request, task: str, feature: str) -> str:
    """The answer depends on more than the prompt: system text, model and decoding settings are part of the key."""
    parts = _shape_parts(request, task, feature)
    parts.insert(2, request.prompt or "")
    return _digest(parts)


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
                       metadata={"semantic_cache": True, "cache_entry": str(entry.uuid)})


def _hit(entry):
    from apps.intelligence.models import AISemanticCacheHit

    with transaction.atomic():
        AISemanticCacheHit.objects.create(entry=entry, user_id=entry.user_id, saved_usd=entry.cost_usd)
    return _response(entry)


def _embedding_of(entry) -> list[float]:
    try:
        value = json.loads(entry.embedding)
    except (TypeError, ValueError):
        return []
    return value if isinstance(value, list) else []


def lookup(request, task: str, feature: str, user_id: int | None):
    """(cached response or None, embedding used or None). Never raises into the caller."""
    if not enabled() or not user_id or len(request.prompt or "") < MIN_CHARS:
        return None, None
    try:
        from apps.intelligence.models import AISemanticCacheEntry

        now = timezone.now()
        sha = _key(request, task, feature)
        with transaction.atomic():  # a savepoint: a failed query must not poison the caller's transaction
            exact = AISemanticCacheEntry.objects.filter(user_id=user_id, task=task, feature=feature,
                                                        prompt_sha256=sha, expires_at__gt=now).first()
        if exact is not None:
            return _hit(exact), None
        if feature not in SEMANTIC_FEATURES:
            return None, None
        from apps.intelligence.gateway import embed

        vector = embed([request.prompt], feature="semantic_cache", user_id=user_id).embeddings[0]
        best, best_score = None, 0.0
        with transaction.atomic():
            rows = (AISemanticCacheEntry.objects
                    .filter(user_id=user_id, task=task, feature=feature, expires_at__gt=now,
                            shape_sha256=_shape(request, task, feature))
                    .only("pk", "embedding").order_by("-created_at")[:MAX_ENTRIES])
            for entry in rows:
                score = _cosine(vector, _embedding_of(entry))
                if score > best_score:
                    best, best_score = entry, score
            full = None
            if best is not None and best_score >= SIMILARITY:
                full = AISemanticCacheEntry.objects.filter(pk=best.pk).first()
        if best is not None and best_score >= SIMILARITY:
            if full is not None:
                return _hit(full), vector
        return None, vector
    except Exception:
        return None, None


def purge_expired() -> int:
    from apps.intelligence.models import AISemanticCacheEntry

    deleted, _ = AISemanticCacheEntry.objects.filter(expires_at__lt=timezone.now()).delete()
    return deleted


def store(request, task: str, feature: str, user_id: int | None, response, embedding=None) -> None:
    """Save a fresh answer for future semantic hits. Best effort: never fail the user's call."""
    if not enabled() or not user_id or len(request.prompt or "") < MIN_CHARS or not response.content:
        return
    try:
        from apps.intelligence.models import AISemanticCacheEntry

        sha = _key(request, task, feature)
        now = timezone.now()
        if AISemanticCacheEntry.objects.filter(user_id=user_id, task=task, feature=feature,
                                               prompt_sha256=sha, expires_at__gt=now).exists():
            return
        if embedding is None and feature in SEMANTIC_FEATURES:
            from apps.intelligence.gateway import embed

            embedding = embed([request.prompt], feature="semantic_cache", user_id=user_id).embeddings[0]
        with transaction.atomic():
            AISemanticCacheEntry.objects.create(
                user_id=user_id, task=task, feature=feature, prompt_sha256=sha,
                shape_sha256=_shape(request, task, feature),
                embedding=json.dumps(embedding or []), response=response.content,
                model_id=(response.model or "")[:200], cost_usd=Decimal(str(response.cost_usd or 0)),
                expires_at=now + timedelta(days=TTL_DAYS),
            )
            AISemanticCacheEntry.objects.filter(user_id=user_id, expires_at__lt=now).delete()
            stale = list(AISemanticCacheEntry.objects.filter(user_id=user_id)
                         .order_by("-created_at").values_list("pk", flat=True)[MAX_ENTRIES:])
            if stale:
                AISemanticCacheEntry.objects.filter(pk__in=stale).delete()
    except Exception:
        return

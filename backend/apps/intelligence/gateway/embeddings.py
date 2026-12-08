"""
Embeddings through the gateway (spec 01b task 5).

SAFETY: stored vectors have a fixed size (settings.EMBEDDING_DIMENSIONS, 1024 today). A provider that returns
another size would corrupt search, so every answer is checked and refused when the size differs.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from decimal import Decimal

from django.conf import settings

from . import budget, usage
from .errors import AIProviderError
from .providers import ResolvedRoute, _http
from .resolve import enabled, resolve
from .sanitize import scrub

DEFAULT_BEDROCK_MODEL = "cohere.embed-english-v3"
BEDROCK_ALIASES = {
    "cohere-embed-v3": "cohere.embed-english-v3",
    "cohere-embed-multilingual": "cohere.embed-multilingual-v3",
}
BEDROCK_COST_PER_1K = Decimal("0.0001")


def expected_dimensions() -> int:
    return int(getattr(settings, "EMBEDDING_DIMENSIONS", 1024))


@dataclass
class EmbedResult:
    embeddings: list[list[float]]
    model: str
    provider: str
    dimensions: int
    tokens_used: int
    cost_usd: float


def _bedrock(route: ResolvedRoute, texts: list[str], input_type: str) -> tuple[list[list[float]], int]:
    from apps.intelligence.bedrock_client import get_runtime_client

    model_id = BEDROCK_ALIASES.get(route.model_id, route.model_id) or DEFAULT_BEDROCK_MODEL
    try:
        resp = get_runtime_client().invoke_model(
            modelId=model_id,
            body=json.dumps({"texts": texts, "input_type": input_type, "truncate": "END"}),
        )
        data = json.loads(resp["body"].read())
    except Exception as e:
        raise AIProviderError(f"Bedrock embedding error: {scrub(type(e).__name__)}") from e
    vectors = data.get("embeddings", [])
    if not vectors:
        raise AIProviderError("No embeddings returned from Bedrock.")
    return vectors, sum(len(t.split()) for t in texts)


def _openai(route: ResolvedRoute, texts: list[str]) -> tuple[list[list[float]], int]:
    if not route.base_url:
        raise AIProviderError("An OpenAI-compatible provider needs a base URL.")
    headers = {"content-type": "application/json"}
    if route.api_key:
        headers["authorization"] = f"Bearer {route.api_key}"
    body: dict = {"model": route.model_id, "input": texts}
    # OpenAI text-embedding-3 models can shorten their output to the size we store.
    if "embedding-3" in route.model_id:
        body["dimensions"] = expected_dimensions()
    data = _http(route, "POST", route.base_url.rstrip("/") + "/embeddings", headers=headers, json=body)
    try:
        vectors = [row["embedding"] for row in sorted(data["data"], key=lambda r: r.get("index", 0))]
    except (KeyError, TypeError) as e:
        raise AIProviderError("The provider answer had no embeddings.") from e
    return vectors, int((data.get("usage") or {}).get("prompt_tokens", 0))


def embed(texts: list[str], *, model: str = "", input_type: str = "search_document", feature: str = "embeddings",
          user_id: int | None = None) -> EmbedResult:
    if not texts:
        return EmbedResult([], model, "", expected_dimensions(), 0, 0.0)
    budget.check(feature)
    route = resolve("embeddings") if enabled() else None
    if route is None:
        route = ResolvedRoute(provider="bedrock", model_id=model or DEFAULT_BEDROCK_MODEL, source="env",
                              task="embeddings")
    start = time.time()
    from . import redaction

    classes = redaction.policy_for(route.provider)
    sent = [redaction.redact(t, classes) for t in texts] if classes else texts  # per-provider policy (spec 11.1)
    try:
        if route.provider == "bedrock":
            vectors, tokens = _bedrock(route, sent, input_type)
            cost = float(BEDROCK_COST_PER_1K * Decimal(tokens) / 1000)
        elif route.provider == "openai_compat":
            vectors, tokens = _openai(route, sent)
            cost = float(route.cost_in_per_1k * Decimal(tokens) / 1000)
        else:
            raise AIProviderError(f"Provider {route.provider} cannot make embeddings here. Use Bedrock or an "
                                  "OpenAI-compatible endpoint.")
        dims = len(vectors[0])
        if dims != expected_dimensions() or any(len(v) != dims for v in vectors) or len(vectors) != len(texts):
            raise AIProviderError(
                f"The model returned vectors of size {dims}; the search index stores {expected_dimensions()}. "
                "Pick a model that makes the right size.")
    except AIProviderError as e:
        usage.record(route=route, task="embeddings", feature=feature, user_id=user_id, error=type(e).__name__)
        raise
    resp = type("R", (), {"tokens_in": tokens, "tokens_out": 0, "cost_usd": cost,
                          "latency_ms": int((time.time() - start) * 1000)})()
    usage.record(route=route, task="embeddings", feature=feature, user_id=user_id, response=resp)
    return EmbedResult(vectors, route.model_id, route.provider, dims, tokens, cost)

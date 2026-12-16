"""
Provider adapters for the AI gateway. Plain HTTPS through httpx, so no new SDK package is needed.

Every adapter takes a ResolvedRoute and an LLMRequest and returns an LLMResponse. The key is
used only to build the request. Errors are scrubbed (gateway/sanitize.py) before they leave here.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import quote

import httpx

from apps.intelligence.llm_plugin import LLMRequest, LLMResponse

from .errors import AIProviderError
from .sanitize import scrub

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ResolvedRoute:
    provider: str
    model_id: str
    source: str = "db"  # "db" route or "env" legacy Bedrock
    base_url: str = ""
    api_key: str = ""
    route_id: int | None = None
    task: str = ""
    temperature: float | None = None
    max_tokens: int | None = None
    timeout_s: int = 30
    retries: int = 1
    cost_in_per_1k: Decimal = Decimal("0")
    cost_out_per_1k: Decimal = Decimal("0")
    # Spec 13 R5: prompt-cache prices per 1000 tokens. 0 = not in the price list (see _cache_cost for the fallback).
    cache_read_per_1k: Decimal = Decimal("0")
    cache_write_per_1k: Decimal = Decimal("0")
    fallback: "ResolvedRoute | None" = None

    def __repr__(self) -> str:  # never print the key
        return f"ResolvedRoute({self.provider}:{self.model_id}, {self.source})"


def _cost(route: ResolvedRoute, tin: int, tout: int) -> float:
    return float(route.cost_in_per_1k * Decimal(tin) / 1000 + route.cost_out_per_1k * Decimal(tout) / 1000)


def _cache_cost(route: ResolvedRoute, read: int, write: int) -> float:
    """Cost of prompt-cache tokens. Without a listed price: reads at the input price, writes at 1.25x the input
    price (the usual 5-minute cache write), so a missing price never makes a call look cheaper than it was."""
    if not (read or write):
        return 0.0
    rate_read = route.cache_read_per_1k or route.cost_in_per_1k
    rate_write = route.cache_write_per_1k or (route.cost_in_per_1k * Decimal("1.25"))
    return float(rate_read * Decimal(read) / 1000 + rate_write * Decimal(write) / 1000)


def _cache_meta(read, write) -> dict:
    """LLMResponse.metadata keys usage.record() stores. Only keys the provider actually reported."""
    out = {}
    if read is not None:
        out["cache_read_tokens"] = max(0, int(read))
    if write is not None:
        out["cache_write_tokens"] = max(0, int(write))
    return out


# Anthropic caches a prefix only from about 1024 tokens (2048 on Haiku); 4 characters is about one token.
CACHE_MIN_CHARS = 4096


def prompt_cache_on() -> bool:
    """The `ai_prompt_cache` switch (seeded OFF). A cache write costs 1.25x, so it pays only for reused prompts."""
    try:
        from apps.core.flags import is_enabled

        return is_enabled("ai_prompt_cache", default=False)
    except Exception:
        return False


def _billed(route: ResolvedRoute, tin: int, tout: int) -> LLMResponse | None:
    """The usage of a call that failed after the provider counted tokens, so it still reaches budgets and caps."""
    if not (tin or tout):
        return None
    return LLMResponse(content="", model=route.model_id, tokens_in=tin, tokens_out=tout, cost_usd=_cost(route, tin, tout))


def _request(route: ResolvedRoute, method: str, url: str, *, headers: dict, json: dict | None = None):
    """One HTTP call with the route's timeout. Status errors become AIProviderError without the key."""
    secrets = (route.api_key,)
    try:
        r = httpx.request(method, url, headers=headers, json=json, timeout=float(route.timeout_s))
    except httpx.TimeoutException as e:
        raise AIProviderError("The provider timed out.", retryable=True) from e
    except httpx.HTTPError as e:
        raise AIProviderError(f"Network error: {scrub(type(e).__name__, secrets)}", retryable=True) from e
    if r.status_code >= 400:
        detail = ""
        try:
            body = r.json()
            err = body.get("error", body) if isinstance(body, dict) else body
            detail = err.get("message", "") if isinstance(err, dict) else str(err)
        except Exception:
            detail = r.text[:200]
        raise AIProviderError(
            f"Provider answered {r.status_code}: {scrub(detail, secrets)}",
            retryable=r.status_code in (408, 409, 429) or r.status_code >= 500,
            status=r.status_code,
        )
    return r


def _http(route: ResolvedRoute, method: str, url: str, *, headers: dict, json: dict | None = None) -> dict:
    try:
        return _request(route, method, url, headers=headers, json=json).json()
    except ValueError as e:
        raise AIProviderError("The provider sent an unreadable answer.", retryable=False) from e


def _http_text(route: ResolvedRoute, method: str, url: str, *, headers: dict) -> str:
    """For batch results, which Anthropic returns as JSON Lines rather than one JSON document."""
    return _request(route, method, url, headers=headers).text


def _params(route: ResolvedRoute, request: LLMRequest) -> tuple[int, float]:
    max_tokens = route.max_tokens or request.max_tokens
    temperature = route.temperature if route.temperature is not None else request.temperature
    return int(max_tokens), float(temperature)


class AnthropicProvider:
    DEFAULT_URL = "https://api.anthropic.com"
    supports_batch = True

    def _batch_headers(self, route: ResolvedRoute) -> dict:
        return {"x-api-key": route.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"}

    def _batch_params(self, route: ResolvedRoute, request: LLMRequest) -> dict:
        max_tokens, temperature = _params(route, request)
        params = {
            "model": route.model_id,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [{"role": "user", "content": request.prompt}],
        }
        if request.system_prompt:
            params["system"] = request.system_prompt
        return params

    def create_batch(self, route: ResolvedRoute, items: list[tuple[str, LLMRequest]]) -> str:
        """Submit [(custom_id, request)] and return the provider's batch id."""
        body = {"requests": [{"custom_id": cid, "params": self._batch_params(route, req)} for cid, req in items]}
        data = _http(route, "POST", (route.base_url or self.DEFAULT_URL).rstrip("/") + "/v1/messages/batches",
                     headers=self._batch_headers(route), json=body)
        return str(data.get("id") or "")

    def _batch_url(self, route: ResolvedRoute, batch_id: str, suffix: str = "") -> str:
        safe_id = quote(batch_id, safe="")
        return (route.base_url or self.DEFAULT_URL).rstrip("/") + f"/v1/messages/batches/{safe_id}{suffix}"

    def batch_status(self, route: ResolvedRoute, batch_id: str) -> str:
        data = _http(route, "GET", self._batch_url(route, batch_id), headers=self._batch_headers(route), json=None)
        return str(data.get("processing_status") or data.get("status") or "")

    def batch_results(self, route: ResolvedRoute, batch_id: str) -> dict[str, tuple[LLMResponse | None, str]]:
        """Read the JSONL results once. The caller records usage and hands the text on; we never store it."""
        text = _http_text(route, "GET", self._batch_url(route, batch_id, "/results"),
                          headers=self._batch_headers(route))
        try:
            from apps.intelligence.pricing import price_for

            price = price_for(route.provider, route.model_id)
            discount = (price.batch_discount or Decimal(0)) if price is not None else Decimal(0)
            discount = min(max(discount, Decimal(0)), Decimal(1))
        except (ImportError, AttributeError):
            logger.warning("batch_discount_unavailable provider=%s", route.provider)
            discount = Decimal(0)
        out: dict[str, tuple[LLMResponse | None, str]] = {}
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
                cid = str(row.get("custom_id") or "")
                result = row.get("result") or {}
                if result.get("type") != "succeeded":
                    out[cid] = (None, str(result.get("type") or "error"))
                    continue
                message = result.get("message") or {}
                body_text = "".join(b.get("text", "") for b in message.get("content", []) if isinstance(b, dict))
                usage = message.get("usage", {}) or {}
                tin, tout = int(usage.get("input_tokens", 0) or 0), int(usage.get("output_tokens", 0) or 0)
                cread, cwrite = usage.get("cache_read_input_tokens"), usage.get("cache_creation_input_tokens")
                cost = _cost(route, tin, tout) + _cache_cost(route, int(cread or 0), int(cwrite or 0))
                cost = float(Decimal(str(cost)) * (Decimal(1) - discount))
                out[cid] = (LLMResponse(content=body_text, model=route.model_id, tokens_in=tin, tokens_out=tout,
                                        cost_usd=cost, metadata=_cache_meta(cread, cwrite)), "")
            except (AttributeError, TypeError, ValueError):
                continue  # one bad line must not lose the other results
        return out

    def complete(self, route: ResolvedRoute, request: LLMRequest) -> LLMResponse:
        max_tokens, temperature = _params(route, request)
        body = {
            "model": route.model_id,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [{"role": "user", "content": request.prompt}],
        }
        if request.system_prompt:
            if len(request.system_prompt) >= CACHE_MIN_CHARS and prompt_cache_on():  # short prompts skip the lookup
                # spec 13 R5: the system prompt is the stable prefix; mark it cacheable
                body["system"] = [{"type": "text", "text": request.system_prompt,
                                   "cache_control": {"type": "ephemeral"}}]
            else:
                body["system"] = request.system_prompt
        start = time.time()
        data = _http(
            route, "POST", (route.base_url or self.DEFAULT_URL).rstrip("/") + "/v1/messages",
            headers={"x-api-key": route.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json=body,
        )
        text = "".join(b.get("text", "") for b in data.get("content", []) if isinstance(b, dict))
        usage = data.get("usage", {}) or {}
        tin, tout = int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0))
        # input_tokens does not include cached tokens on Anthropic; they are billed at their own prices
        cread, cwrite = usage.get("cache_read_input_tokens"), usage.get("cache_creation_input_tokens")
        cost = _cost(route, tin, tout) + _cache_cost(route, int(cread or 0), int(cwrite or 0))
        return LLMResponse(content=text, model=route.model_id, tokens_in=tin, tokens_out=tout,
                           latency_ms=int((time.time() - start) * 1000), cost_usd=cost,
                           metadata=_cache_meta(cread, cwrite))


class OpenAICompatProvider:
    """OpenAI, OpenRouter, Together, a local server: anything with /chat/completions."""

    def complete(self, route: ResolvedRoute, request: LLMRequest) -> LLMResponse:
        if not route.base_url:
            raise AIProviderError("An OpenAI-compatible provider needs a base URL.")
        max_tokens, temperature = _params(route, request)
        messages = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        messages.append({"role": "user", "content": request.prompt})
        body = {"model": route.model_id, "messages": messages, "max_tokens": max_tokens, "temperature": temperature}
        if request.json_mode:
            body["response_format"] = {"type": "json_object"}
        headers = {"content-type": "application/json"}
        if route.api_key:
            headers["authorization"] = f"Bearer {route.api_key}"
        start = time.time()
        data = _http(route, "POST", route.base_url.rstrip("/") + "/chat/completions", headers=headers, json=body)
        usage = data.get("usage", {}) or {}
        tin, tout = int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as e:
            raise AIProviderError("The provider answer had no text.", partial=_billed(route, tin, tout)) from e
        # OpenAI-style caching is automatic; cached tokens are part of prompt_tokens and are recorded, not re-priced
        cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
        return LLMResponse(content=text, model=route.model_id, tokens_in=tin, tokens_out=tout,
                           latency_ms=int((time.time() - start) * 1000), cost_usd=_cost(route, tin, tout),
                           metadata=_cache_meta(cached, None))


class GoogleProvider:
    DEFAULT_URL = "https://generativelanguage.googleapis.com"

    def complete(self, route: ResolvedRoute, request: LLMRequest) -> LLMResponse:
        max_tokens, temperature = _params(route, request)
        body = {
            "contents": [{"role": "user", "parts": [{"text": request.prompt}]}],
            "generationConfig": {"maxOutputTokens": max_tokens, "temperature": temperature},
        }
        if request.system_prompt:
            body["systemInstruction"] = {"parts": [{"text": request.system_prompt}]}
        url = (route.base_url or self.DEFAULT_URL).rstrip("/") + f"/v1beta/models/{route.model_id}:generateContent"
        start = time.time()
        # The key goes in a header, never in the URL, so it cannot show up in an error message.
        data = _http(route, "POST", url, headers={"x-goog-api-key": route.api_key, "content-type": "application/json"},
                     json=body)
        usage = data.get("usageMetadata", {}) or {}
        tin, tout = int(usage.get("promptTokenCount", 0)), int(usage.get("candidatesTokenCount", 0))
        try:
            parts = data["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts)
        except (KeyError, IndexError, TypeError) as e:
            raise AIProviderError("The provider answer had no text.", partial=_billed(route, tin, tout)) from e
        # cachedContentTokenCount is part of promptTokenCount; recorded, not re-priced
        return LLMResponse(content=text, model=route.model_id, tokens_in=tin, tokens_out=tout,
                           latency_ms=int((time.time() - start) * 1000), cost_usd=_cost(route, tin, tout),
                           metadata=_cache_meta(usage.get("cachedContentTokenCount"), None))


class BedrockProvider:
    """The existing Bedrock plugin. Credentials come from the server (IAM role or env), as before."""

    def complete(self, route: ResolvedRoute, request: LLMRequest) -> LLMResponse:
        from apps.intelligence.bedrock_plugin import BedrockLLMPlugin

        max_tokens, temperature = _params(route, request)
        req = LLMRequest(
            prompt=request.prompt, system_prompt=request.system_prompt,
            model=route.model_id or request.model, max_tokens=max_tokens, temperature=temperature,
            json_mode=request.json_mode, user_id=request.user_id, operation=request.operation,
        )
        try:
            resp = BedrockLLMPlugin().generate(req)
        except Exception as e:  # boto errors can carry request ids, never keys
            raise AIProviderError(f"Bedrock error: {scrub(type(e).__name__)}", retryable=False) from e
        if route.source == "db" and (route.cost_in_per_1k or route.cost_out_per_1k):
            resp.cost_usd = _cost(route, resp.tokens_in, resp.tokens_out)
        return resp


PROVIDERS = {
    "anthropic": AnthropicProvider(),
    "openai_compat": OpenAICompatProvider(),
    "google": GoogleProvider(),
    "bedrock": BedrockProvider(),
}

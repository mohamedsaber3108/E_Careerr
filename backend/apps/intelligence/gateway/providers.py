"""
Provider adapters for the AI gateway. Plain HTTPS through httpx, so no new SDK package is needed.

Every adapter takes a ResolvedRoute and an LLMRequest and returns an LLMResponse. The key is
used only to build the request. Errors are scrubbed (gateway/sanitize.py) before they leave here.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from decimal import Decimal

import httpx

from apps.intelligence.llm_plugin import LLMRequest, LLMResponse

from .errors import AIProviderError
from .sanitize import scrub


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
    fallback: "ResolvedRoute | None" = None

    def __repr__(self) -> str:  # never print the key
        return f"ResolvedRoute({self.provider}:{self.model_id}, {self.source})"


def _cost(route: ResolvedRoute, tin: int, tout: int) -> float:
    return float(route.cost_in_per_1k * Decimal(tin) / 1000 + route.cost_out_per_1k * Decimal(tout) / 1000)


def _billed(route: ResolvedRoute, tin: int, tout: int) -> LLMResponse | None:
    """The usage of a call that failed after the provider counted tokens, so it still reaches budgets and caps."""
    if not (tin or tout):
        return None
    return LLMResponse(content="", model=route.model_id, tokens_in=tin, tokens_out=tout, cost_usd=_cost(route, tin, tout))


def _http(route: ResolvedRoute, method: str, url: str, *, headers: dict, json: dict) -> dict:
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
    try:
        return r.json()
    except ValueError as e:
        raise AIProviderError("The provider sent an unreadable answer.", retryable=False) from e


def _params(route: ResolvedRoute, request: LLMRequest) -> tuple[int, float]:
    max_tokens = route.max_tokens or request.max_tokens
    temperature = route.temperature if route.temperature is not None else request.temperature
    return int(max_tokens), float(temperature)


class AnthropicProvider:
    DEFAULT_URL = "https://api.anthropic.com"

    def complete(self, route: ResolvedRoute, request: LLMRequest) -> LLMResponse:
        max_tokens, temperature = _params(route, request)
        body = {
            "model": route.model_id,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [{"role": "user", "content": request.prompt}],
        }
        if request.system_prompt:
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
        return LLMResponse(content=text, model=route.model_id, tokens_in=tin, tokens_out=tout,
                           latency_ms=int((time.time() - start) * 1000), cost_usd=_cost(route, tin, tout))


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
        return LLMResponse(content=text, model=route.model_id, tokens_in=tin, tokens_out=tout,
                           latency_ms=int((time.time() - start) * 1000), cost_usd=_cost(route, tin, tout))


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
        return LLMResponse(content=text, model=route.model_id, tokens_in=tin, tokens_out=tout,
                           latency_ms=int((time.time() - start) * 1000), cost_usd=_cost(route, tin, tout))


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

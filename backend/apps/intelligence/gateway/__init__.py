"""
THE model gateway (spec 01b). Every AI text call in the platform goes through `generate()`.

    from apps.intelligence import gateway
    response = gateway.generate(LLMRequest(prompt=..., operation="cv_parsing"), feature="cv_parsing")

How a call is routed
1. Budget check: a used-up hard-stop budget refuses the call (AIBudgetExceeded). A reached plan or user-daily
   limit first gets a cheaper route and a shorter answer (spec 13 R4); only then does it refuse.
2. If the gateway is switched ON in the admin and an active route exists for the task, that route is used,
   then its fallback route if the first one fails.
3. Otherwise the legacy path runs: AWS Bedrock with the server's own credentials, exactly as before.
Every call, success or failure, writes one AIUsage row (tokens, cost, latency, error class; no text, no key).

SDK clients and keys live only inside this package. apps/intelligence/tests/test_single_gateway.py enforces it.
"""
from __future__ import annotations

import dataclasses
import time

from apps.intelligence.llm_plugin import LLMRequest, LLMResponse

from . import budget, limits, redaction, usage
from .embeddings import embed
from .errors import AIBudgetExceeded, AIGatewayError, AINotConfigured, AIPIIBlocked, AIProviderError
from .providers import PROVIDERS, ResolvedRoute
from .resolve import enabled, invalidate, resolve
from .sanitize import scrub
import logging

logger = logging.getLogger(__name__)

__all__ = [
    "generate", "embed", "test_connection", "task_for", "invalidate", "enabled", "resolve",
    "AIBudgetExceeded", "AIGatewayError", "AINotConfigured", "AIPIIBlocked", "AIProviderError", "ResolvedRoute",
]

_ALIAS_TASK = {"haiku": "fast", "sonnet": "chat"}


def task_for(request: LLMRequest) -> str:
    """The gateway task of a request: explicit `task`, else derived from the model alias."""
    task = getattr(request, "task", "") or ""
    if task:
        return task
    return _ALIAS_TASK.get(request.model, "chat")


def _legacy_route(request: LLMRequest, task: str) -> ResolvedRoute:
    return ResolvedRoute(provider="bedrock", model_id=request.model, source="env", task=task)


def _call(route: ResolvedRoute, request: LLMRequest) -> LLMResponse:
    provider = PROVIDERS.get(route.provider)
    if provider is None:
        raise AIProviderError(f"Unknown provider: {route.provider}")
    attempts = max(1, int(route.retries) + 1)
    last: AIProviderError | None = None
    for i in range(attempts):
        try:
            return provider.complete(route, request)
        except AIProviderError as e:
            last = e
            if not e.retryable or i == attempts - 1:
                break
            time.sleep(min(0.25 * (2 ** i), 2.0))
    assert last is not None
    raise last


def _alert(route: ResolvedRoute, err: Exception) -> None:
    try:
        from apps.core.admin_notifications import raise_notification

        raise_notification(
            category="ai", severity="warning", title=f"AI provider failing: {route.provider}",
            body=scrub(err, (route.api_key,)), dedupe_key=f"ai:provider:{route.provider}:{route.source}",
            entity_ref=f"route:{route.route_id or 'env'}",
        )
    except Exception:
        logger.warning("__init__._alert: suppressed error", exc_info=True)


def generate(request: LLMRequest, *, feature: str = "") -> LLMResponse:
    task = task_for(request)
    feature = feature or request.operation or "unknown"
    budget.check(feature)  # raises AIBudgetExceeded at a used-up hard stop; alerts once per threshold
    limit_hit = limits.hit_for(request.user_id)  # spec 13 R4: this person's plan/daily limit

    from apps.payments import ai_credits

    ai_credits.precheck(request.user_id, feature)  # 402 upgrade_required when enforced and out of credits

    from apps.intelligence import semantic_cache

    cache_embedding = None
    if semantic_cache.enabled():
        cached, cache_embedding = semantic_cache.lookup(request, task, feature, request.user_id)
        if cached is not None:
            return cached

    primary = resolve(task) if enabled() else None
    degraded_kind = ""
    if limit_hit is not None:
        degraded = limits.degraded(request, primary)
        if degraded is None:
            limits.raise_for(limit_hit)  # no cheaper answer: show the upgrade / come-back-tomorrow note
        primary, request = degraded
        degraded_kind = limit_hit["kind"]
    chain: list[ResolvedRoute] = []
    r = primary
    while r is not None:
        chain.append(r)
        r = r.fallback
    if not chain:
        chain = [_legacy_route(request, task)]

    last_exc: Exception | None = None
    for route in chain:
        try:
            # per-provider redaction policy (spec 11.1): the text a provider gets has its configured classes cut
            resp = _call(route, redaction.apply_request(request, route.provider))
            # no-PII mode: the user's own name goes back into [NAME] in the reply that only this user sees (AI-11)
            fixed = redaction.restore_own_name(request.user_id, [request.prompt], resp.content,
                                              [request.system_prompt])
            if fixed != resp.content:
                resp = dataclasses.replace(resp, content=fixed)
        except AIProviderError as e:
            last_exc = e
            usage.record(route=route, task=task, feature=feature, user_id=request.user_id,
                         error=type(e).__name__, response=getattr(e, "partial", None), request=request)
            _alert(route, e)
            continue
        if degraded_kind:
            resp = dataclasses.replace(resp, metadata={**resp.metadata, "budget_degraded": degraded_kind})
        usage.record(route=route, task=task, feature=feature, user_id=request.user_id, response=resp, request=request)
        ai_credits.charge(request.user_id, feature)  # only a successful call costs credits
        if not limit_hit and not degraded_kind:
            semantic_cache.store(request, task, feature, request.user_id, resp, cache_embedding)
        return resp
    assert last_exc is not None
    raise last_exc


def test_connection(*, provider: str, model_id: str, api_key: str = "", base_url: str = "",
                    timeout_s: int = 15) -> dict:
    """One tiny live call. Returns {ok, latency_ms, model, provider, error}. The error text never has the key."""
    route = ResolvedRoute(provider=provider, model_id=model_id, source="db", base_url=base_url,
                          api_key=api_key, timeout_s=timeout_s, retries=0)
    req = LLMRequest(prompt="Reply with the single word: ok", max_tokens=8, temperature=0.0, operation="connection_test")
    start = time.time()
    try:
        impl = PROVIDERS.get(provider)
        if impl is None:
            raise AIProviderError(f"Unknown provider: {provider}")
        impl.complete(route, req)
    except AIProviderError as e:
        return {"ok": False, "latency_ms": int((time.time() - start) * 1000), "model": model_id,
                "provider": provider, "error": scrub(e, (api_key,))}
    except Exception as e:
        return {"ok": False, "latency_ms": int((time.time() - start) * 1000), "model": model_id,
                "provider": provider, "error": scrub(type(e).__name__, (api_key,))}
    return {"ok": True, "latency_ms": int((time.time() - start) * 1000), "model": model_id,
            "provider": provider, "error": ""}


def test_routes(task: str = "") -> list[dict]:
    """Live check of every active route (or the one task): [{task, provider, model, ok, latency_ms, error, fallback}].

    Text tasks make one tiny completion, embeddings make one real embedding (and check the vector size), voice
    routes are listed as not testable because a check needs audio. The key never appears in a result.
    """
    from apps.intelligence.models import AIModelRoute

    qs = AIModelRoute.objects.select_related("credential", "fallback_route__credential").filter(is_active=True)
    if task:
        qs = qs.filter(task=task)
    out = []
    for r in qs.order_by("task"):
        cred = r.credential
        row = {"route_id": r.pk, "task": r.task, "provider": cred.provider, "model": r.model_id,
               "fallback": (r.fallback_route.model_id if r.fallback_route_id else "")}
        if r.task in ("voice_stt", "voice_tts"):
            out.append({**row, "ok": None, "latency_ms": 0, "error": "Needs audio, so it cannot be tested here."})
            continue
        if r.task == "embeddings":
            from .embeddings import expected_dimensions

            route = ResolvedRoute(provider=cred.provider, model_id=r.model_id, source="db", base_url=cred.base_url,
                                  api_key=cred.api_key or "", task="embeddings", timeout_s=r.timeout_s, retries=0)
            start = time.time()
            try:
                from . import embeddings as emb

                if cred.provider == "bedrock":
                    vectors, _ = emb._bedrock(route, ["ok"], "search_query")
                elif cred.provider == "openai_compat":
                    vectors, _ = emb._openai(route, ["ok"])
                else:
                    raise AIProviderError(f"Provider {cred.provider} cannot make embeddings here.")
                dims = len(vectors[0])
                err = "" if dims == expected_dimensions() else f"Vector size {dims}, the index stores {expected_dimensions()}."
            except AIProviderError as e:
                err = scrub(e, (cred.api_key or "",))
            out.append({**row, "ok": not err, "latency_ms": int((time.time() - start) * 1000), "error": err})
            continue
        res = test_connection(provider=cred.provider, model_id=r.model_id, api_key=cred.api_key or "",
                              base_url=cred.base_url, timeout_s=r.timeout_s)
        out.append({**row, "ok": res["ok"], "latency_ms": res["latency_ms"], "error": res["error"]})
    return out

"""
Model for the tool-using agents (Rashid and the admin assistant). They run on pydantic-ai, which needs its own
integration package per provider.

- gateway off, or the task's route is Bedrock: the agent runs on Bedrock (the default), with the route's model id.
- the task's route is Anthropic, OpenAI-compatible or Google: the agent runs on that route through
  http_agent_model (gateway HTTPS adapter, same key, timeout, fallback and usage rows), with no extra SDK.
"""
from __future__ import annotations

import structlog

from . import budget
from .resolve import enabled, resolve

logger = structlog.get_logger()


def build_agent_model(task: str = "chat", alias: str = "sonnet", feature: str = "agent"):
    from apps.intelligence.bedrock_plugin import MODEL_ALIASES

    budget.check(feature)  # a used-up budget stops agents too
    model_id = MODEL_ALIASES.get(alias, MODEL_ALIASES.get("sonnet"))
    route = resolve(task) if enabled() else None
    if route is not None:
        if route.provider == "bedrock":
            model_id = MODEL_ALIASES.get(route.model_id, route.model_id) or model_id
        else:
            from .http_agent_model import build_http_agent_model, supports

            if supports(route.provider):
                return build_http_agent_model(route, task=task, feature=feature)
            logger.warning("agent_model_unknown_provider", provider=route.provider)
    try:
        from pydantic_ai.models.bedrock import BedrockConverseModel
        from pydantic_ai.providers.bedrock import BedrockProvider

        from apps.intelligence.bedrock_client import get_runtime_client

        return BedrockConverseModel(model_id, provider=BedrockProvider(bedrock_client=get_runtime_client()))
    except Exception as exc:  # pragma: no cover - the plain model string needs the same integration
        logger.warning("agent_model_explicit_provider_failed", error_class=type(exc).__name__)
        return f"bedrock:{model_id}"


def fingerprint(task: str) -> str:
    """Changes whenever the admin changes the route (provider, model, key, URL, fallback) for `task`.

    Agents are long-lived singletons, so they compare this before each run and rebuild their model when it
    moved. That is what makes "switch provider or model without redeploy" true for Rashid and the admin agent.
    """
    import hashlib

    if not enabled():
        return "off"
    parts: list[str] = []
    r = resolve(task)
    while r is not None and len(parts) < 4:
        parts.append(f"{r.route_id}|{r.provider}|{r.model_id}|{r.base_url}|{r.timeout_s}|{r.retries}|"
                     f"{hashlib.sha256((r.api_key or '').encode()).hexdigest()[:12]}")
        r = r.fallback
    return "none" if not parts else hashlib.sha256("\n".join(parts).encode()).hexdigest()[:16]

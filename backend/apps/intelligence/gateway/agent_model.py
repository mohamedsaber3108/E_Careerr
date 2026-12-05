"""
Model for the tool-using agents (Rashid and the admin assistant). They run on pydantic-ai, which needs its own
integration package per provider. Today only Bedrock is installed, so:

- gateway off, or the task's route is Bedrock: the agent runs on Bedrock, with the route's model id when set.
- the task's route is another provider: the agent still runs on Bedrock (the installed integration) and an
  alert tells the admin. Spec 05 adds the other providers to agents.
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
            try:
                from apps.core.admin_notifications import raise_notification

                raise_notification(
                    category="ai", severity="warning",
                    title=f"The {task} agent runs on Bedrock, not {route.provider}",
                    body="Tool-using agents support Bedrock only for now. Text features use your route.",
                    dedupe_key=f"ai:agent:{task}:{route.provider}", entity_ref=f"route:{route.route_id}",
                )
            except Exception:
                pass
    try:
        from pydantic_ai.models.bedrock import BedrockConverseModel
        from pydantic_ai.providers.bedrock import BedrockProvider

        from apps.intelligence.bedrock_client import get_runtime_client

        return BedrockConverseModel(model_id, provider=BedrockProvider(bedrock_client=get_runtime_client()))
    except Exception as exc:  # pragma: no cover - the plain model string needs the same integration
        logger.warning("agent_model_explicit_provider_failed", error_class=type(exc).__name__)
        return f"bedrock:{model_id}"

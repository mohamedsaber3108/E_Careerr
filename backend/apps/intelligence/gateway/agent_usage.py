"""
Who an agent run is for, so its AIUsage rows carry the user (Rashid) or the staff member (admin agent).

Agents are long-lived singletons and their model has no request, so callers wrap a run in `acting_for(...)`.
The value lives in a ContextVar: asyncio tasks and asgiref's sync_to_async copy it, so the HTTP agent model
(gateway/http_agent_model.py) sees it inside the run and writes one row per model request.

Bedrock runs use pydantic-ai's own Bedrock model, which writes no row, so `record_run` writes one row for the
whole run from the run's token usage. Runs on the HTTP model already wrote their rows and are skipped here.
"""
from __future__ import annotations

import contextlib
import contextvars
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Actor:
    user_id: int | None = None
    staff_id: int | None = None


_actor: contextvars.ContextVar[Actor] = contextvars.ContextVar("ai_agent_actor", default=Actor())


def current() -> Actor:
    return _actor.get()


@contextlib.contextmanager
def acting_for(*, user_id: int | None = None, staff_id: int | None = None):
    token = _actor.set(Actor(user_id=user_id, staff_id=staff_id))
    try:
        yield
    finally:
        _actor.reset(token)


def _tokens(result) -> tuple[int, int]:
    u = getattr(result, "usage", None)
    if callable(u):
        u = u()
    return int(getattr(u, "input_tokens", 0) or 0), int(getattr(u, "output_tokens", 0) or 0)


def record_run(agent, result, *, task: str, feature: str, user_id: int | None = None,
               staff_id: int | None = None, latency_ms: int = 0) -> None:
    """One AIUsage row for a Bedrock agent run. No-op for the HTTP model (it records per request)."""
    from pydantic_ai.models.function import FunctionModel

    from apps.intelligence.llm_plugin import LLMResponse

    from . import usage
    from .providers import ResolvedRoute

    model = getattr(agent, "model", None)
    if isinstance(model, FunctionModel):
        return
    model_id = str(getattr(model, "model_name", "") or model or "")
    tin, tout = _tokens(result)
    try:
        from apps.intelligence.bedrock_plugin import MODEL_COSTS

        rates = MODEL_COSTS.get(model_id, {"input_per_1k": 0, "output_per_1k": 0})
        cost = float(Decimal(str(rates["input_per_1k"])) * tin / 1000 + Decimal(str(rates["output_per_1k"])) * tout / 1000)
    except Exception:
        cost = 0.0
    route = ResolvedRoute(provider="bedrock", model_id=model_id.removeprefix("bedrock:"), source="env", task=task)
    usage.record(route=route, task=task, feature=feature, user_id=user_id, staff_id=staff_id,
                 response=LLMResponse(content="", model=route.model_id, tokens_in=tin, tokens_out=tout,
                                      latency_ms=latency_ms, cost_usd=cost))

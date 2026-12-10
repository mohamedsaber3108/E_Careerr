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
from dataclasses import dataclass, field
from decimal import Decimal
from types import SimpleNamespace
import logging

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Actor:
    user_id: int | None = None
    staff_id: int | None = None
    # Per-run memo for redaction.known_names_for (one lookup per run, not per model turn).
    names_memo: dict = field(default_factory=dict, compare=False, hash=False, repr=False)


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


# The request-time check (RequiresFeature ai_credits, action=rashid_message) and this charge must use one weight.
CHARGE_ACTION = {"rashid_agent": "rashid_message"}


def _charge(user_id, feature: str) -> None:
    """ai_credits for a finished agent run (spec 01b task 7). Staff and system runs are exempt in ai_credits."""
    if not user_id:
        return
    try:
        from apps.payments import ai_credits

        ai_credits.charge(user_id, CHARGE_ACTION.get(feature, feature))
    except Exception:
        logger.warning("agent_usage._charge: suppressed error", exc_info=True)


def record_run(agent, result, *, task: str, feature: str, user_id: int | None = None,
               staff_id: int | None = None, latency_ms: int = 0) -> None:
    """Charge the run's ai_credits once, and write one AIUsage row for a Bedrock run (the HTTP model already
    wrote one row per request)."""
    from pydantic_ai.models.function import FunctionModel

    from apps.intelligence.llm_plugin import LLMResponse

    from . import usage
    from .providers import ResolvedRoute

    _charge(user_id, feature)  # one successful agent run costs the user's credits once, in the gateway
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
    text_in, text_out = ("", "")
    if not (tin or tout):  # the run reported no usage: usage.record estimates it per script and flags the row
        text_in, text_out = _run_text(result)
    usage.record(route=route, task=task, feature=feature, user_id=user_id, staff_id=staff_id,
                 response=LLMResponse(content=text_out, model=route.model_id, tokens_in=tin, tokens_out=tout,
                                      latency_ms=latency_ms, cost_usd=cost),
                 request=SimpleNamespace(system_prompt="", prompt=text_in))


def _run_text(result) -> tuple[str, str]:
    """(everything sent to the model, the answer) of an agent run, for the estimate only. Never stored."""
    sent: list[str] = []
    try:
        for m in list(result.all_messages())[:-1]:  # the last message is the answer, counted as output
            sent.append(str(getattr(m, "instructions", "") or ""))
            for p in getattr(m, "parts", []):
                c = getattr(p, "content", None)
                sent.append(c if isinstance(c, str) else "")
                args = getattr(p, "args", None)
                sent.append(args if isinstance(args, str) else "")
    except Exception:
        logger.warning("agent_usage._run_text: suppressed error", exc_info=True)
    return "\n".join(s for s in sent if s), str(getattr(result, "output", "") or "")

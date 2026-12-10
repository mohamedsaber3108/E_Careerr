"""
Tool-using agent model for non-Bedrock routes (Anthropic, OpenAI-compatible, Google).

pydantic-ai ships one integration package per provider and only Bedrock is installed, so this module builds a
`FunctionModel` that speaks each provider's wire format over the gateway's own HTTPS adapter (`providers._http`).
Same key handling, timeouts, error scrubbing and fallback route as the text features. No SDK, no new package.
"""
from __future__ import annotations

import json
import time

from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    RetryPromptPart,
    SystemPromptPart,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.usage import RequestUsage

from . import usage
from .errors import AIProviderError
from .providers import ResolvedRoute, _http, _params

_DEFAULT_MAX_TOKENS = 4096
_GOOGLE_DROP = {"additionalProperties", "$schema", "title", "$defs", "default", "examples"}


def _text(content) -> str:
    if isinstance(content, str):
        return content
    return "".join(c if isinstance(c, str) else str(getattr(c, "content", "")) for c in content)


def _neutral(messages: list[ModelMessage], instructions: str | None):
    """Provider-neutral turns: (system, [{"role": user|assistant, "text", "calls", "results"}])."""
    system: list[str] = [instructions] if instructions else []
    turns: list[dict] = []
    for m in messages:
        if isinstance(m, ModelRequest):
            turn = {"role": "user", "text": [], "calls": [], "results": []}
            for p in m.parts:
                if isinstance(p, SystemPromptPart):
                    system.append(p.content)
                elif isinstance(p, UserPromptPart):
                    turn["text"].append(_text(p.content))
                elif isinstance(p, ToolReturnPart):
                    turn["results"].append({"id": p.tool_call_id, "name": p.tool_name, "content": p.model_response_str()})
                elif isinstance(p, RetryPromptPart):
                    if p.tool_name:
                        turn["results"].append({"id": p.tool_call_id, "name": p.tool_name, "content": p.model_response()})
                    else:
                        turn["text"].append(p.model_response())
            if m.instructions and m.instructions not in system:
                system.append(m.instructions)
            turns.append(turn)
        elif isinstance(m, ModelResponse):
            turn = {"role": "assistant", "text": [], "calls": [], "results": []}
            for p in m.parts:
                if isinstance(p, TextPart):
                    turn["text"].append(p.content)
                elif isinstance(p, ToolCallPart):
                    turn["calls"].append({"id": p.tool_call_id, "name": p.tool_name, "args": p.args_as_dict()})
            turns.append(turn)
    return "\n\n".join(s for s in system if s), turns


def _tools(info: AgentInfo):
    return [*info.function_tools, *info.output_tools]


def _openai(route: ResolvedRoute, system: str, turns: list[dict], info: AgentInfo):
    msgs = [{"role": "system", "content": system}] if system else []
    for t in turns:
        if t["role"] == "assistant":
            m = {"role": "assistant", "content": "".join(t["text"]) or None}
            if t["calls"]:
                m["tool_calls"] = [
                    {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": json.dumps(c["args"])}}
                    for c in t["calls"]
                ]
            msgs.append(m)
        else:
            for r in t["results"]:
                msgs.append({"role": "tool", "tool_call_id": r["id"], "content": r["content"]})
            if t["text"]:
                msgs.append({"role": "user", "content": "\n".join(t["text"])})
    max_tokens, temperature = _params_for(route)
    body = {"model": route.model_id, "messages": msgs, "max_tokens": max_tokens, "temperature": temperature}
    tools = _tools(info)
    if tools:
        body["tools"] = [
            {"type": "function", "function": {"name": d.name, "description": d.description or "", "parameters": d.parameters_json_schema}}
            for d in tools
        ]
    headers = {"content-type": "application/json"}
    if route.api_key:
        headers["authorization"] = f"Bearer {route.api_key}"
    if not route.base_url:
        raise AIProviderError("An OpenAI-compatible provider needs a base URL.")
    data = _http(route, "POST", route.base_url.rstrip("/") + "/chat/completions", headers=headers, json=body)
    try:
        msg = data["choices"][0]["message"]
    except (KeyError, IndexError, TypeError) as e:
        raise AIProviderError("The provider answer had no text.") from e
    parts = []
    if msg.get("content"):
        parts.append(TextPart(msg["content"]))
    for c in msg.get("tool_calls") or []:
        fn = c.get("function", {})
        parts.append(ToolCallPart(fn.get("name", ""), fn.get("arguments") or "{}", tool_call_id=c.get("id") or fn.get("name", "")))
    u = data.get("usage") or {}
    return parts, int(u.get("prompt_tokens", 0)), int(u.get("completion_tokens", 0))


def _anthropic(route: ResolvedRoute, system: str, turns: list[dict], info: AgentInfo):
    msgs: list[dict] = []

    def add(role: str, blocks: list[dict]) -> None:
        if not blocks:
            return
        if msgs and msgs[-1]["role"] == role:  # Anthropic wants strictly alternating roles
            msgs[-1]["content"].extend(blocks)
        else:
            msgs.append({"role": role, "content": blocks})

    for t in turns:
        if t["role"] == "assistant":
            blocks = [{"type": "text", "text": x} for x in t["text"] if x]
            blocks += [{"type": "tool_use", "id": c["id"], "name": c["name"], "input": c["args"]} for c in t["calls"]]
            add("assistant", blocks)
        else:
            blocks = [{"type": "tool_result", "tool_use_id": r["id"], "content": r["content"]} for r in t["results"]]
            blocks += [{"type": "text", "text": x} for x in t["text"] if x]
            add("user", blocks)
    max_tokens, temperature = _params_for(route)
    body = {"model": route.model_id, "max_tokens": max_tokens, "temperature": temperature, "messages": msgs}
    if system:
        body["system"] = system
    tools = _tools(info)
    if tools:
        body["tools"] = [{"name": d.name, "description": d.description or "", "input_schema": d.parameters_json_schema} for d in tools]
    from .providers import AnthropicProvider

    data = _http(
        route, "POST", (route.base_url or AnthropicProvider.DEFAULT_URL).rstrip("/") + "/v1/messages",
        headers={"x-api-key": route.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        json=body,
    )
    parts = []
    for b in data.get("content", []) or []:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text" and b.get("text"):
            parts.append(TextPart(b["text"]))
        elif b.get("type") == "tool_use":
            parts.append(ToolCallPart(b.get("name", ""), b.get("input") or {}, tool_call_id=b.get("id") or b.get("name", "")))
    u = data.get("usage") or {}
    return parts, int(u.get("input_tokens", 0)), int(u.get("output_tokens", 0))


def _clean_schema(node):
    if isinstance(node, dict):
        return {k: _clean_schema(v) for k, v in node.items() if k not in _GOOGLE_DROP}
    if isinstance(node, list):
        return [_clean_schema(v) for v in node]
    return node


def _google(route: ResolvedRoute, system: str, turns: list[dict], info: AgentInfo):
    contents: list[dict] = []
    for t in turns:
        if t["role"] == "assistant":
            parts = [{"text": x} for x in t["text"] if x]
            parts += [{"functionCall": {"name": c["name"], "args": c["args"]}} for c in t["calls"]]
            role = "model"
        else:
            parts = [{"functionResponse": {"name": r["name"], "response": {"result": r["content"]}}} for r in t["results"]]
            parts += [{"text": x} for x in t["text"] if x]
            role = "user"
        if parts:
            contents.append({"role": role, "parts": parts})
    max_tokens, temperature = _params_for(route)
    body = {"contents": contents, "generationConfig": {"maxOutputTokens": max_tokens, "temperature": temperature}}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    tools = _tools(info)
    if tools:
        body["tools"] = [{"functionDeclarations": [
            {"name": d.name, "description": d.description or "", "parameters": _clean_schema(d.parameters_json_schema)}
            for d in tools
        ]}]
    from .providers import GoogleProvider

    url = (route.base_url or GoogleProvider.DEFAULT_URL).rstrip("/") + f"/v1beta/models/{route.model_id}:generateContent"
    data = _http(route, "POST", url, headers={"x-goog-api-key": route.api_key, "content-type": "application/json"}, json=body)
    try:
        raw = data["candidates"][0]["content"]["parts"]
    except (KeyError, IndexError, TypeError) as e:
        raise AIProviderError("The provider answer had no text.") from e
    parts = []
    for i, p in enumerate(raw):
        if p.get("text"):
            parts.append(TextPart(p["text"]))
        elif "functionCall" in p:
            fc = p["functionCall"]
            parts.append(ToolCallPart(fc.get("name", ""), fc.get("args") or {}, tool_call_id=f"{fc.get('name', '')}-{i}"))
    u = data.get("usageMetadata") or {}
    return parts, int(u.get("promptTokenCount", 0)), int(u.get("candidatesTokenCount", 0))


def _params_for(route: ResolvedRoute) -> tuple[int, float]:
    max_tokens = route.max_tokens or _DEFAULT_MAX_TOKENS
    temperature = route.temperature if route.temperature is not None else 0.3
    return int(max_tokens), float(temperature)


def _sent_and_got(system: str, turns: list[dict], parts) -> tuple[str, str]:
    """Text sent and text answered, for the estimate when the provider reported no usage. Never stored."""
    sent = [system]
    for t in turns:
        sent += t["text"] + [json.dumps(c["args"]) for c in t["calls"]] + [str(r["content"]) for r in t["results"]]
    got = [p.content if isinstance(p, TextPart) else str(p.args) for p in parts]
    return "\n".join(s for s in sent if s), "\n".join(got)


def _record(rt: ResolvedRoute, task: str, feature: str, tin: int, tout: int, latency_ms: int = 0,
            sent: str = "", got: str = "") -> None:
    from types import SimpleNamespace

    from apps.intelligence.llm_plugin import LLMResponse

    from .agent_usage import current

    who = current()
    cost = float(rt.cost_in_per_1k * tin / 1000 + rt.cost_out_per_1k * tout / 1000)
    usage.record(route=rt, task=task, feature=feature, user_id=who.user_id, staff_id=who.staff_id,
                 response=LLMResponse(content=got, model=rt.model_id, tokens_in=tin, tokens_out=tout,
                                      latency_ms=latency_ms, cost_usd=cost),
                 request=SimpleNamespace(system_prompt="", prompt=sent))


_ADAPTERS = {"openai_compat": _openai, "anthropic": _anthropic, "google": _google}


def supports(provider: str) -> bool:
    return provider in _ADAPTERS


def _restore_own_name(parts: list, system: str, turns: list[dict]) -> list:
    """No-PII mode: put the acting user's own name back into [NAME] in reply text (AI-11, see redaction)."""
    if not any(isinstance(p, TextPart) and "[NAME]" in p.content for p in parts):
        return parts
    from .agent_usage import current
    from .redaction import own_name_for_reply, turn_texts

    name = own_name_for_reply(current().user_id, turn_texts(turns), [system])
    if not name:
        return parts
    return [TextPart(p.content.replace("[NAME]", name)) if isinstance(p, TextPart) else p for p in parts]


def build_http_agent_model(route: ResolvedRoute, *, task: str = "chat", feature: str = "agent") -> FunctionModel:
    """A pydantic-ai model for `route`. A failing primary goes to the route's fallback, as text calls do."""
    chain: list[ResolvedRoute] = []
    r: ResolvedRoute | None = route
    while r is not None and len(chain) < 3:
        if supports(r.provider):
            chain.append(r)
        r = r.fallback

    def call(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        system, turns = _neutral(messages, info.instructions)
        last: Exception | None = None
        for rt in chain:
            for _attempt in range(1 + max(0, rt.retries)):
                started = time.time()
                try:
                    from .redaction import apply_turns

                    r_system, r_turns = apply_turns(system, turns, rt.provider)  # per-provider policy (spec 11.1)
                    parts, tin, tout = _ADAPTERS[rt.provider](rt, r_system, r_turns, info)
                    # estimate on what the provider really received and returned, then put the user's own name back
                    sent, got = ("", "") if (tin or tout) else _sent_and_got(r_system, r_turns, parts)
                    _record(rt, task, feature, tin, tout, int((time.time() - started) * 1000), sent, got)
                    parts = _restore_own_name(parts, system, turns)
                    return ModelResponse(parts=parts or [TextPart("")], usage=RequestUsage(input_tokens=tin, output_tokens=tout),
                                         model_name=rt.model_id)
                except AIProviderError as exc:
                    last = exc
                    from .agent_usage import current

                    who = current()
                    usage.record(route=rt, task=task, feature=feature, user_id=who.user_id, staff_id=who.staff_id,
                                 error=type(exc).__name__)
                    if not getattr(exc, "retryable", False):
                        break
                    time.sleep(0)  # no backoff inside an agent turn; the next route or retry follows at once
        raise last or AIProviderError("No usable AI route.")

    async def call_async(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        # Blocking HTTP and the usage rows (ORM) run off the event loop, as the repo's other agent tools do.
        from asgiref.sync import sync_to_async

        return await sync_to_async(call)(messages, info)

    return FunctionModel(call_async, model_name=f"{route.provider}:{route.model_id}")

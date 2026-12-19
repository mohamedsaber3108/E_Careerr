"""Spec 05 R1.1 and spec 01b: Rashid and the admin agent follow the provider the admin sets. No network."""
import json

import httpx
import pytest
from asgiref.sync import async_to_sync
from django.core.cache import cache
from pydantic_ai import Agent
from pydantic_ai.models.test import TestModel

from apps.intelligence import gateway
from apps.intelligence.gateway import agent_model
from apps.intelligence.models import AIGatewayConfig, AIModelRoute, AIProviderCredential, AIUsage

KEY = "sk-AGENTCANARY0123456789abcd"


@pytest.fixture(autouse=True)
def _fresh():
    cache.clear()
    gateway.invalidate()


def _route(provider, task="chat", model="m-1", **extra):
    cfg = AIGatewayConfig.get()
    cfg.enabled = True
    cfg.save()
    base = {"openai_compat": "https://o.test/v1", "anthropic": "", "google": "", "bedrock": ""}[provider]
    cred = AIProviderCredential.objects.create(provider=provider, label=provider, base_url=base,
                                               api_key="" if provider == "bedrock" else KEY,
                                               key_last4=KEY[-4:], is_active=True)
    return AIModelRoute.objects.create(task=task, credential=cred, model_id=model, is_active=True, **extra)


def _agent(model):
    agent = Agent(model, instructions="You are Rashid.")

    @agent.tool_plain
    def lookup(topic: str) -> str:
        """Look a topic up."""
        return f"facts about {topic}"

    return agent


def _wire(monkeypatch, replies):
    """Serve `replies` in order from a fake httpx.request. Returns the list of sent calls."""
    sent = []

    def fake(method, url, headers=None, json=None, timeout=None):
        sent.append({"url": url, "headers": headers, "json": json})
        return httpx.Response(200, json=replies[min(len(sent), len(replies)) - 1], request=httpx.Request(method, url))

    monkeypatch.setattr(httpx, "request", fake)
    return sent


OPENAI = [
    {"choices": [{"message": {"content": None, "tool_calls": [
        {"id": "c1", "type": "function", "function": {"name": "lookup", "arguments": '{"topic": "cv"}'}}]}}],
     "usage": {"prompt_tokens": 5, "completion_tokens": 2}},
    {"choices": [{"message": {"content": "done openai"}}], "usage": {"prompt_tokens": 7, "completion_tokens": 3}},
]
ANTHROPIC = [
    {"content": [{"type": "tool_use", "id": "t1", "name": "lookup", "input": {"topic": "cv"}}],
     "usage": {"input_tokens": 5, "output_tokens": 2}},
    {"content": [{"type": "text", "text": "done anthropic"}], "usage": {"input_tokens": 7, "output_tokens": 3}},
]
GOOGLE = [
    {"candidates": [{"content": {"parts": [{"functionCall": {"name": "lookup", "args": {"topic": "cv"}}}]}}],
     "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 2}},
    {"candidates": [{"content": {"parts": [{"text": "done google"}]}}],
     "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 3}},
]


@pytest.mark.django_db
@pytest.mark.parametrize("provider,replies,url_part,key_header", [
    ("openai_compat", OPENAI, "o.test/v1/chat/completions", "authorization"),
    ("anthropic", ANTHROPIC, "api.anthropic.com/v1/messages", "x-api-key"),
    ("google", GOOGLE, "models/m-1:generateContent", "x-goog-api-key"),
])
def test_agent_runs_a_tool_loop_on_the_admin_chosen_provider(monkeypatch, provider, replies, url_part, key_header):
    _route(provider)
    sent = _wire(monkeypatch, replies)
    model = agent_model.build_agent_model("chat", "sonnet", feature="rashid_agent")
    result = async_to_sync(_agent(model).run)("help me")
    assert result.output == f"done {provider.split('_')[0]}"
    assert len(sent) == 2 and url_part in sent[0]["url"]
    assert KEY in sent[0]["headers"][key_header]
    assert KEY not in json.dumps(sent[0]["json"]) and "facts about cv" in json.dumps(sent[1]["json"])
    assert "You are Rashid." in json.dumps(sent[0]["json"])
    rows = AIUsage.objects.filter(feature="rashid_agent", provider=provider, ok=True)
    assert rows.count() == 2 and rows.first().task == "chat"
    assert KEY not in json.dumps(list(AIUsage.objects.values()), default=str)


@pytest.mark.django_db
def test_bedrock_stays_the_default_with_no_route_or_gateway_off(monkeypatch):
    captured = []

    class Fake:
        def __init__(self, model_id, provider=None):
            captured.append(model_id)

    monkeypatch.setattr("pydantic_ai.models.bedrock.BedrockConverseModel", Fake)
    monkeypatch.setattr("pydantic_ai.providers.bedrock.BedrockProvider", lambda **kw: object())
    monkeypatch.setattr("apps.intelligence.bedrock_client.get_runtime_client", lambda: object())
    assert isinstance(agent_model.build_agent_model("chat", "sonnet"), Fake)  # no route
    _route("openai_compat")
    cfg = AIGatewayConfig.get()
    cfg.enabled = False
    cfg.save()
    assert isinstance(agent_model.build_agent_model("chat", "sonnet"), Fake)  # gateway off
    assert len(captured) == 2


@pytest.mark.django_db
def test_each_task_follows_its_own_route_and_a_change_applies_without_redeploy(monkeypatch):
    fast = _route("anthropic", task="fast", model="small-1")
    _route("openai_compat", task="chat", model="big-1")
    sent = []

    def fake(method, url, headers=None, json=None, timeout=None):
        sent.append({"url": url, "json": json})
        body = ANTHROPIC[1] if "anthropic" in url else OPENAI[1]
        return httpx.Response(200, json=body, request=httpx.Request(method, url))

    monkeypatch.setattr(httpx, "request", fake)
    async_to_sync(_agent(agent_model.build_agent_model("fast", "haiku")).run)("x")
    assert "anthropic.com" in sent[0]["url"] and sent[0]["json"]["model"] == "small-1"
    async_to_sync(_agent(agent_model.build_agent_model("chat", "sonnet")).run)("x")
    assert "o.test" in sent[1]["url"] and sent[1]["json"]["model"] == "big-1"
    # the admin edits the fast route: the next agent uses it at once (saving clears the cache)
    fast.model_id = "small-2"
    fast.save()
    async_to_sync(_agent(agent_model.build_agent_model("fast", "haiku")).run)("x")
    assert sent[2]["json"]["model"] == "small-2"


@pytest.mark.django_db
def test_fallback_route_serves_the_agent_when_the_primary_fails(monkeypatch):
    primary = _route("anthropic", task="chat", model="p-1", retries=0)
    fb = _route("openai_compat", task="reasoning", model="f-1")
    primary.fallback_route = fb
    primary.save()
    calls = []

    def fake(method, url, headers=None, json=None, timeout=None):
        calls.append(url)
        if "anthropic" in url:
            return httpx.Response(503, json={"error": {"message": f"down {KEY}"}}, request=httpx.Request(method, url))
        return httpx.Response(200, json=OPENAI[1], request=httpx.Request(method, url))

    monkeypatch.setattr(httpx, "request", fake)
    out = async_to_sync(_agent(agent_model.build_agent_model("chat", "sonnet")).run)("x").output
    assert out == "done openai" and "anthropic" in calls[0] and "o.test" in calls[-1]
    errs = AIUsage.objects.filter(ok=False)
    assert errs.exists() and KEY not in json.dumps(list(errs.values()), default=str)


@pytest.mark.django_db
def test_a_failing_agent_route_raises_a_scrubbed_error(monkeypatch):
    _route("google", retries=0)
    monkeypatch.setattr(httpx, "request", lambda m, u, **kw: httpx.Response(
        401, json={"error": {"message": f"bad key {KEY}"}}, request=httpx.Request(m, u)))
    with pytest.raises(Exception) as e:
        async_to_sync(_agent(agent_model.build_agent_model("chat", "sonnet")).run)("x")
    assert KEY not in str(e.value)


@pytest.mark.django_db
def test_test_models_still_drive_agents_built_by_the_gateway():
    """pydantic-ai's own TestModel can stand in for any provider model: the agent code does not care."""
    _route("anthropic")
    agent = _agent(agent_model.build_agent_model("chat", "sonnet"))
    with agent.override(model=TestModel(call_tools=["lookup"])):
        assert "facts about" in async_to_sync(agent.run)("x").output


@pytest.mark.django_db
def test_test_routes_reports_latency_and_result_per_task(monkeypatch):
    _route("openai_compat", task="chat", model="c-1")
    _route("openai_compat", task="fast", model="f-1")
    _route("openai_compat", task="embeddings", model="e-1")
    _route("openai_compat", task="voice_stt", model="v-1")

    def fake(method, url, headers=None, json=None, timeout=None):
        if "embeddings" in url:
            body = {"data": [{"embedding": [0.1] * 1024, "index": 0}], "usage": {"prompt_tokens": 1}}
        elif json["model"] == "f-1":
            return httpx.Response(401, json={"error": {"message": f"nope {KEY}"}}, request=httpx.Request(method, url))
        else:
            body = OPENAI[1]
        return httpx.Response(200, json=body, request=httpx.Request(method, url))

    monkeypatch.setattr(httpx, "request", fake)
    res = {r["task"]: r for r in gateway.test_routes()}
    assert res["chat"]["ok"] is True and res["chat"]["latency_ms"] >= 0
    assert res["fast"]["ok"] is False and KEY not in res["fast"]["error"]
    assert res["embeddings"]["ok"] is True
    assert res["voice_stt"]["ok"] is None
    assert [r["task"] for r in gateway.test_routes("chat")] == ["chat"]


@pytest.mark.django_db
def test_cached_rashid_and_admin_agents_rebuild_when_the_route_changes(monkeypatch):
    """Switching provider, model or key in the admin reaches the long-lived agents with no redeploy."""
    from apps.intelligence import admin_agent, agent as rashid_agent

    monkeypatch.setattr(rashid_agent, "_rashid_agent", None)
    monkeypatch.setattr(admin_agent, "_admin_agent", None)
    chat = _route("openai_compat", task="chat", model="a-1")
    fast = _route("anthropic", task="fast", model="s-1")
    first_r, first_a = rashid_agent.get_rashid_agent(), admin_agent.get_admin_agent()
    assert rashid_agent.get_rashid_agent() is first_r and admin_agent.get_admin_agent() is first_a  # unchanged: reused
    assert first_r.model.model_name == "openai_compat:a-1" and first_a.model.model_name == "anthropic:s-1"
    chat.model_id = "a-2"
    chat.save()
    fast.credential.provider = "google"
    fast.credential.save()
    second_r, second_a = rashid_agent.get_rashid_agent(), admin_agent.get_admin_agent()
    assert second_r is not first_r and second_r.model.model_name == "openai_compat:a-2"
    assert second_a is not first_a and second_a.model.model_name == "google:s-1"
    # a rotated key also counts as a change
    chat.credential.api_key = "sk-FAKE-TEST-ROTATED0123456789abcdefgh"
    chat.credential.save()
    assert rashid_agent.get_rashid_agent() is not second_r


@pytest.mark.django_db
def test_agent_usage_rows_carry_the_user_or_the_staff_member(monkeypatch):
    from django.contrib.auth import get_user_model

    from apps.intelligence.gateway.agent_usage import acting_for

    User = get_user_model()
    seeker = User.objects.create_user(email="seeker-u@example.test", password=None, role="jobseeker")
    staff = User.objects.create_user(email="staff-u@example.test", password=None, role="admin")
    _route("openai_compat")
    _wire(monkeypatch, OPENAI)
    with acting_for(user_id=seeker.pk):
        async_to_sync(_agent(agent_model.build_agent_model("chat", "sonnet", feature="rashid_agent")).run)("x")
    rows = AIUsage.objects.filter(feature="rashid_agent")
    assert rows.count() == 2 and set(rows.values_list("user_id", flat=True)) == {seeker.pk}
    assert set(rows.values_list("staff_id", flat=True)) == {None}
    _wire(monkeypatch, OPENAI)
    with acting_for(staff_id=staff.pk):
        async_to_sync(_agent(agent_model.build_agent_model("chat", "sonnet", feature="admin_agent")).run)("x")
    admin_rows = AIUsage.objects.filter(feature="admin_agent")
    assert set(admin_rows.values_list("staff_id", flat=True)) == {staff.pk}
    assert set(admin_rows.values_list("user_id", flat=True)) == {None}  # staff work never hits customer credit


@pytest.mark.django_db
def test_bedrock_agent_runs_write_one_row_with_tokens_and_skip_the_http_model():
    from types import SimpleNamespace

    from django.contrib.auth import get_user_model

    from apps.intelligence.gateway.agent_usage import record_run
    from pydantic_ai.models.function import FunctionModel

    u = get_user_model().objects.create_user(email="bed-u@example.test", password=None, role="jobseeker")
    usage = SimpleNamespace(input_tokens=1000, output_tokens=500)
    bedrock_agent = SimpleNamespace(model=SimpleNamespace(model_name="us.anthropic.claude-sonnet"))
    record_run(bedrock_agent, SimpleNamespace(usage=lambda: usage), task="chat", feature="rashid_agent", user_id=u.pk)
    row = AIUsage.objects.get()
    assert (row.user_id, row.provider, row.tokens_in, row.tokens_out, row.task) == (u.pk, "bedrock", 1000, 500, "chat")
    http_agent = SimpleNamespace(model=FunctionModel(lambda m, i: None))
    record_run(http_agent, SimpleNamespace(usage=usage), task="chat", feature="rashid_agent", user_id=u.pk)
    assert AIUsage.objects.count() == 1  # the HTTP model already recorded its own rows

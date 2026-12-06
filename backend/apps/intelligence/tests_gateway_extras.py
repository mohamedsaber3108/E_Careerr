"""Spec 01b task 5: embeddings, voice and agents go through the gateway too."""
import io
import json
from decimal import Decimal

import httpx
import pytest
from django.core.cache import cache

from apps.intelligence import gateway
from apps.intelligence.models import (
    AIBudget, AIGatewayConfig, AIModelRoute, AIProviderCredential, AIUsage,
)

KEY = "sk-EMBEDCANARY0123456789abcd"


@pytest.fixture(autouse=True)
def _fresh():
    cache.clear()
    gateway.invalidate()


class FakeBedrockClient:
    def __init__(self, dims=1024):
        self.dims = dims
        self.calls = []

    def invoke_model(self, modelId, body):
        self.calls.append((modelId, json.loads(body)))
        n = len(json.loads(body)["texts"])
        return {"body": io.BytesIO(json.dumps({"embeddings": [[0.1] * self.dims for _ in range(n)]}).encode())}


@pytest.mark.django_db
def test_embeddings_default_to_bedrock_cohere_and_count_usage(monkeypatch):
    fake = FakeBedrockClient()
    monkeypatch.setattr("apps.intelligence.bedrock_client.get_runtime_client", lambda: fake)
    r = gateway.embed(["hello world", "second text"], model="cohere-embed-v3", input_type="search_query")
    assert r.dimensions == 1024 and len(r.embeddings) == 2 and r.provider == "bedrock"
    assert fake.calls[0][0] == "cohere.embed-english-v3" and fake.calls[0][1]["input_type"] == "search_query"
    u = AIUsage.objects.get()
    assert (u.task, u.feature, u.source, u.ok) == ("embeddings", "embeddings", "env", True)


@pytest.mark.django_db
def test_a_model_with_the_wrong_vector_size_is_refused(monkeypatch):
    monkeypatch.setattr("apps.intelligence.bedrock_client.get_runtime_client", lambda: FakeBedrockClient(dims=768))
    with pytest.raises(gateway.AIProviderError) as e:
        gateway.embed(["x"])
    assert "768" in str(e.value) and "1024" in str(e.value)
    assert AIUsage.objects.get().ok is False


@pytest.mark.django_db
def test_openai_compatible_embeddings_route(monkeypatch):
    cred = AIProviderCredential.objects.create(provider="openai_compat", label="E", base_url="https://e.test/v1",
                                               api_key=KEY, key_last4=KEY[-4:], is_active=True)
    AIModelRoute.objects.create(task="embeddings", credential=cred, model_id="text-embedding-3-large", is_active=True)
    cfg = AIGatewayConfig.get()
    cfg.enabled = True
    cfg.save()
    seen = {}

    def fake(method, url, headers=None, json=None, timeout=None):
        seen.update(url=url, headers=headers, body=json)
        data = {"data": [{"index": i, "embedding": [0.2] * 1024} for i in range(len(json["input"]))],
                "usage": {"prompt_tokens": 9}}
        return httpx.Response(200, json=data, request=httpx.Request(method, url))

    monkeypatch.setattr(httpx, "request", fake)
    r = gateway.embed(["a", "b"])
    assert r.provider == "openai_compat" and r.tokens_used == 9
    assert seen["url"] == "https://e.test/v1/embeddings" and seen["body"]["dimensions"] == 1024
    assert seen["headers"]["authorization"] == f"Bearer {KEY}"


@pytest.mark.django_db
def test_embedding_budget_stop(monkeypatch):
    monkeypatch.setattr("apps.intelligence.bedrock_client.get_runtime_client", lambda: FakeBedrockClient())
    AIBudget.objects.create(scope="feature", feature_key="embeddings", monthly_limit_usd=Decimal("0.00"))
    with pytest.raises(gateway.AIBudgetExceeded):
        gateway.embed(["x"])


@pytest.mark.django_db
def test_the_vector_plugin_has_no_client_of_its_own(monkeypatch):
    from apps.vectors.plugins.cohere_embed_plugin import CohereEmbedPlugin
    from apps.vectors.plugins.embedding_plugin import EmbeddingRequest

    monkeypatch.setattr("apps.intelligence.bedrock_client.get_runtime_client", lambda: FakeBedrockClient())
    out = CohereEmbedPlugin().generate(EmbeddingRequest(texts=["a"], model="cohere-embed-v3"))
    assert out.dimensions == 1024 and out.embeddings[0][0] == 0.1
    assert not hasattr(CohereEmbedPlugin(), "client")


@pytest.mark.django_db
def test_voice_calls_are_counted_without_audio_or_text():
    from apps.intelligence.gateway.voice import record_voice

    record_voice("voice_tts", ok=True)
    record_voice("voice_stt", ok=False, error="Timeout")
    rows = list(AIUsage.objects.order_by("id").values("task", "feature", "provider", "ok", "error_class"))
    assert rows == [
        {"task": "voice_tts", "feature": "voice", "provider": "aws", "ok": True, "error_class": ""},
        {"task": "voice_stt", "feature": "voice", "provider": "aws", "ok": False, "error_class": "Timeout"},
    ]


@pytest.mark.django_db
def test_agents_follow_a_bedrock_route_and_other_providers_use_the_http_model(monkeypatch):
    from apps.core.models import AdminNotification
    from apps.intelligence.gateway import agent_model

    captured = {}

    class FakeModel:
        def __init__(self, model_id, provider=None):
            captured["id"] = model_id

    monkeypatch.setattr("pydantic_ai.models.bedrock.BedrockConverseModel", FakeModel)
    monkeypatch.setattr("pydantic_ai.providers.bedrock.BedrockProvider", lambda **kw: object())
    monkeypatch.setattr("apps.intelligence.bedrock_client.get_runtime_client", lambda: object())

    cfg = AIGatewayConfig.get()
    cfg.enabled = True
    cfg.save()
    b = AIProviderCredential.objects.create(provider="bedrock", label="IAM", is_active=True)
    AIModelRoute.objects.create(task="chat", credential=b, model_id="us.anthropic.custom-model-v1:0", is_active=True)
    agent_model.build_agent_model("chat", "sonnet")
    assert captured["id"] == "us.anthropic.custom-model-v1:0"

    AIModelRoute.objects.all().delete()
    o = AIProviderCredential.objects.create(provider="openai_compat", label="O", base_url="https://o.test/v1",
                                            api_key=KEY, key_last4=KEY[-4:], is_active=True)
    AIModelRoute.objects.create(task="chat", credential=o, model_id="gpt-x", is_active=True)
    from pydantic_ai.models.function import FunctionModel

    model = agent_model.build_agent_model("chat", "sonnet")
    assert isinstance(model, FunctionModel) and model.model_name == "openai_compat:gpt-x"  # no Bedrock fallback
    assert captured["id"] == "us.anthropic.custom-model-v1:0"  # unchanged since the Bedrock build above
    assert not AdminNotification.objects.filter(dedupe_key="ai:agent:chat:openai_compat").exists()


@pytest.mark.django_db
def test_agents_stop_at_a_used_up_budget():
    from apps.intelligence.gateway import agent_model

    AIBudget.objects.create(scope="global", monthly_limit_usd=Decimal("0.00"))
    with pytest.raises(gateway.AIBudgetExceeded):
        agent_model.build_agent_model("chat", "sonnet")


@pytest.mark.django_db
def test_reasoning_operations_use_the_reasoning_route(monkeypatch):
    from apps.intelligence.career_ai import CareerAIService

    cred = AIProviderCredential.objects.create(provider="openai_compat", label="R", base_url="https://r.test/v1",
                                               api_key=KEY, key_last4=KEY[-4:], is_active=True)
    AIModelRoute.objects.create(task="reasoning", credential=cred, model_id="think-1", is_active=True)
    AIModelRoute.objects.create(task="chat", credential=cred, model_id="talk-1", is_active=True)
    cfg = AIGatewayConfig.get()
    cfg.enabled = True
    cfg.save()
    models = []

    def fake(method, url, headers=None, json=None, timeout=None):
        models.append(json["model"])
        body = {"choices": [{"message": {"content": "{}"}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
        return httpx.Response(200, json=body, request=httpx.Request(method, url))

    monkeypatch.setattr(httpx, "request", fake)
    from apps.intelligence import service as service_module
    from apps.intelligence.circuit_breaker import CircuitBreaker

    monkeypatch.setattr(service_module, "ai_circuit_breaker", CircuitBreaker())
    svc = CareerAIService()
    svc.invoke_model("p", operation="interview_eval")
    svc.invoke_model("p", operation="cv_parsing")
    assert models[0] == "think-1" and models[1] in ("talk-1",)

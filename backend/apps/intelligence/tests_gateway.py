"""Spec 01b tasks 1 and 2: the AI gateway routes, falls back, counts, stops at the budget and hides keys."""
from decimal import Decimal

import httpx
import pytest
from django.core.cache import cache

from apps.intelligence import gateway
from apps.intelligence.gateway import providers as gw_providers
from apps.intelligence.llm_plugin import LLMRequest, LLMResponse
from apps.intelligence.models import (
    AIBudget, AIGatewayConfig, AIModelRoute, AIProviderCredential, AIUsage,
)

CANARY = "sk-CANARYKEY1234567890abcd"


@pytest.fixture(autouse=True)
def _fresh():
    cache.clear()
    gateway.invalidate()
    yield
    gateway.invalidate()


class FakeHTTP:
    """Replaces httpx.request. Collects calls; answers from a queue of (status, json) pairs."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, method, url, headers=None, json=None, timeout=None):
        self.calls.append({"method": method, "url": url, "headers": headers or {}, "json": json, "timeout": timeout})
        status, body = self.answers.pop(0)
        return httpx.Response(status, json=body, request=httpx.Request(method, url))


def _openai_ok(text="hello", tin=11, tout=7):
    return 200, {"choices": [{"message": {"content": text}}], "usage": {"prompt_tokens": tin, "completion_tokens": tout}}


def _route(task="chat", provider="openai_compat", model="gpt-x", key=CANARY, base="https://llm.example.test/v1",
           active=True, **kw):
    cred = AIProviderCredential.objects.create(provider=provider, label=f"{provider}-{model}", base_url=base,
                                               api_key=key, key_last4=key[-4:], is_active=True)
    return AIModelRoute.objects.create(task=task, credential=cred, model_id=model, is_active=active, **kw)


def _on():
    cfg = AIGatewayConfig.get()
    cfg.enabled = True
    cfg.save()


def _req(**kw):
    return LLMRequest(prompt="Hi", model=kw.pop("model", "sonnet"), operation=kw.pop("operation", "unit_test"), **kw)


@pytest.mark.django_db
def test_gateway_is_off_by_default_and_uses_the_legacy_bedrock_path(monkeypatch):
    _route()  # an active route exists, but the gateway switch is off
    seen = {}

    def fake_bedrock(self, route, request):
        seen["route"] = route
        return LLMResponse(content="from bedrock", model="m", tokens_in=3, tokens_out=2, cost_usd=0.001)

    monkeypatch.setattr(gw_providers.BedrockProvider, "complete", fake_bedrock)
    http = FakeHTTP([])
    monkeypatch.setattr(httpx, "request", http)
    out = gateway.generate(_req())
    assert out.content == "from bedrock" and http.calls == []
    assert seen["route"].source == "env"
    u = AIUsage.objects.get()
    assert (u.source, u.provider, u.ok) == ("env", "bedrock", True)


@pytest.mark.django_db
def test_enabled_route_is_used_with_the_key_in_the_header_only(monkeypatch):
    _route()
    _on()
    http = FakeHTTP([_openai_ok("answer")])
    monkeypatch.setattr(httpx, "request", http)
    out = gateway.generate(_req(operation="cover_letter"))
    assert out.content == "answer" and (out.tokens_in, out.tokens_out) == (11, 7)
    call = http.calls[0]
    assert call["url"] == "https://llm.example.test/v1/chat/completions"
    assert call["headers"]["authorization"] == f"Bearer {CANARY}"
    assert CANARY not in str(call["json"]) and CANARY not in call["url"]
    u = AIUsage.objects.get()
    assert (u.source, u.feature, u.model_id) == ("db", "cover_letter", "gpt-x")
    assert CANARY not in repr(u.__dict__)


@pytest.mark.django_db
def test_task_comes_from_the_model_alias():
    assert gateway.task_for(_req(model="haiku")) == "fast"
    assert gateway.task_for(_req(model="sonnet")) == "chat"
    assert gateway.task_for(_req(task="reasoning")) == "reasoning"


@pytest.mark.django_db
def test_fast_and_chat_use_their_own_routes(monkeypatch):
    _route(task="chat", model="big")
    _route(task="fast", model="small")
    _on()
    http = FakeHTTP([_openai_ok(), _openai_ok()])
    monkeypatch.setattr(httpx, "request", http)
    gateway.generate(_req(model="sonnet"))
    gateway.generate(_req(model="haiku"))
    assert [c["json"]["model"] for c in http.calls] == ["big", "small"]


@pytest.mark.django_db
def test_fallback_route_serves_when_the_first_fails(monkeypatch):
    fb = _route(task="fast", model="backup", active=False)
    primary = _route(task="chat", model="main", fallback_route=fb, retries=0)
    assert primary.fallback_route_id == fb.pk
    _on()
    http = FakeHTTP([(500, {"error": {"message": "boom"}}), _openai_ok("saved")])
    monkeypatch.setattr(httpx, "request", http)
    out = gateway.generate(_req())
    assert out.content == "saved"
    assert [c["json"]["model"] for c in http.calls] == ["main", "backup"]
    oks = list(AIUsage.objects.order_by("id").values_list("ok", flat=True))
    assert oks == [False, True]


@pytest.mark.django_db
def test_a_retryable_error_is_retried_then_succeeds(monkeypatch):
    _route(retries=2)
    _on()
    monkeypatch.setattr("time.sleep", lambda s: None)
    http = FakeHTTP([(429, {"error": {"message": "slow down"}}), _openai_ok("ok now")])
    monkeypatch.setattr(httpx, "request", http)
    assert gateway.generate(_req()).content == "ok now" and len(http.calls) == 2


@pytest.mark.django_db
def test_a_bad_key_is_not_retried_and_the_error_has_no_key(monkeypatch):
    _route(retries=3)
    _on()
    http = FakeHTTP([(401, {"error": {"message": f"Incorrect API key provided: {CANARY}"}})])
    monkeypatch.setattr(httpx, "request", http)
    with pytest.raises(gateway.AIProviderError) as e:
        gateway.generate(_req())
    assert CANARY not in str(e.value) and len(http.calls) == 1
    assert CANARY not in "".join(AIUsage.objects.values_list("error_class", flat=True))


@pytest.mark.django_db
def test_anthropic_and_google_shapes(monkeypatch):
    _route(task="chat", provider="anthropic", model="claude-x", base="")
    _on()
    http = FakeHTTP([(200, {"content": [{"type": "text", "text": "hi"}], "usage": {"input_tokens": 4, "output_tokens": 2}})])
    monkeypatch.setattr(httpx, "request", http)
    assert gateway.generate(_req()).content == "hi"
    c = http.calls[0]
    assert c["url"] == "https://api.anthropic.com/v1/messages" and c["headers"]["x-api-key"] == CANARY

    AIModelRoute.objects.all().delete()
    _route(task="chat", provider="google", model="gem-1", base="")
    gateway.invalidate()
    http = FakeHTTP([(200, {"candidates": [{"content": {"parts": [{"text": "g"}]}}],
                            "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 1}})])
    monkeypatch.setattr(httpx, "request", http)
    assert gateway.generate(_req()).content == "g"
    c = http.calls[0]
    assert CANARY not in c["url"] and c["headers"]["x-goog-api-key"] == CANARY


@pytest.mark.django_db
def test_cost_uses_the_route_prices(monkeypatch):
    _route(cost_in_per_1k=Decimal("0.002"), cost_out_per_1k=Decimal("0.01"))
    _on()
    monkeypatch.setattr(httpx, "request", FakeHTTP([_openai_ok(tin=1000, tout=500)]))
    gateway.generate(_req())
    assert AIUsage.objects.get().cost_usd == Decimal("0.007000")


@pytest.mark.django_db
def test_hard_budget_stops_calls_and_raises_an_alert(monkeypatch):
    from apps.core.models import AdminNotification

    _route(cost_in_per_1k=Decimal("1"), cost_out_per_1k=Decimal("1"))
    _on()
    AIBudget.objects.create(scope="global", monthly_limit_usd=Decimal("0.50"), hard_stop=True)
    monkeypatch.setattr(httpx, "request", FakeHTTP([_openai_ok(tin=1000, tout=0)]))
    gateway.generate(_req())  # costs 1.00 USD, over the 0.50 limit
    http = FakeHTTP([])
    monkeypatch.setattr(httpx, "request", http)
    with pytest.raises(gateway.AIBudgetExceeded):
        gateway.generate(_req())
    assert http.calls == []
    assert AdminNotification.objects.filter(category="ai", dedupe_key__startswith="ai:budget:global:month:100:").exists()


@pytest.mark.django_db
def test_feature_budget_only_stops_that_feature(monkeypatch):
    _route(cost_in_per_1k=Decimal("1"))
    _on()
    AIBudget.objects.create(scope="feature", feature_key="cover_letter", monthly_limit_usd=Decimal("0.10"))
    monkeypatch.setattr(httpx, "request", FakeHTTP([_openai_ok(tin=1000), _openai_ok()]))
    gateway.generate(_req(operation="cover_letter"))
    with pytest.raises(gateway.AIBudgetExceeded):
        gateway.generate(_req(operation="cover_letter"))
    assert gateway.generate(_req(operation="cv_parsing")).content == "hello"


@pytest.mark.django_db
def test_ai_service_turns_a_budget_stop_into_a_clean_fallback_without_tripping_the_breaker(monkeypatch):
    from apps.intelligence import service as service_module
    from apps.intelligence.circuit_breaker import CircuitBreaker
    from apps.intelligence.service import AIService

    # other tests may have tripped the process-wide breaker: use a private one
    ai_circuit_breaker = CircuitBreaker()
    monkeypatch.setattr(service_module, "ai_circuit_breaker", ai_circuit_breaker)

    _route(cost_in_per_1k=Decimal("1"))
    _on()
    AIBudget.objects.create(scope="global", monthly_limit_usd=Decimal("0.01"))
    monkeypatch.setattr(httpx, "request", FakeHTTP([_openai_ok(tin=1000)]))
    svc = AIService()
    svc.generate(_req())
    out = svc.generate(_req())
    assert out.metadata.get("budget_exceeded") is True and out.metadata.get("is_fallback") is True
    assert ai_circuit_breaker.is_available()


@pytest.mark.django_db
def test_changing_a_route_takes_effect_without_waiting(monkeypatch):
    r = _route(model="one")
    _on()
    http = FakeHTTP([_openai_ok(), _openai_ok()])
    monkeypatch.setattr(httpx, "request", http)
    gateway.generate(_req())
    r.model_id = "two"
    r.save()  # the save signal clears this process
    gateway.generate(_req())
    assert [c["json"]["model"] for c in http.calls] == ["one", "two"]


@pytest.mark.django_db
def test_inactive_credential_is_ignored_and_legacy_runs(monkeypatch):
    r = _route()
    AIProviderCredential.objects.filter(pk=r.credential_id).update(is_active=False)
    _on()
    gateway.invalidate()
    monkeypatch.setattr(gw_providers.BedrockProvider, "complete",
                        lambda self, route, request: LLMResponse(content="legacy", model="m"))
    assert gateway.generate(_req()).content == "legacy"


def test_test_connection_reports_success_and_scrubs_failures(monkeypatch):
    monkeypatch.setattr(httpx, "request", FakeHTTP([_openai_ok("ok")]))
    r = gateway.test_connection(provider="openai_compat", model_id="m", api_key=CANARY, base_url="https://x.test/v1")
    assert r["ok"] is True and r["error"] == "" and r["model"] == "m" and r["latency_ms"] >= 0
    monkeypatch.setattr(httpx, "request", FakeHTTP([(401, {"error": {"message": f"bad key {CANARY}"}})]))
    r = gateway.test_connection(provider="openai_compat", model_id="m", api_key=CANARY, base_url="https://x.test/v1")
    assert r["ok"] is False and CANARY not in r["error"] and "401" in r["error"]
    r = gateway.test_connection(provider="nope", model_id="m")
    assert r["ok"] is False


def test_resolved_route_never_prints_its_key():
    r = gw_providers.ResolvedRoute(provider="openai_compat", model_id="m", api_key=CANARY)
    assert CANARY not in repr(r) and CANARY not in str(r)

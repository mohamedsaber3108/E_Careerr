"""AI-09: real token usage from the provider, a per-script estimate (flagged) when there is none."""
from decimal import Decimal

import httpx
import pytest
from django.core.cache import cache

from apps.intelligence import gateway
from apps.intelligence.gateway.tokens import estimate_tokens, start_tally
from apps.intelligence.llm_plugin import LLMRequest
from apps.intelligence.models import AIGatewayConfig, AIModelRoute, AIProviderCredential, AIUsage

AR = "مرحبا بكم في منصة الوظائف، نساعدكم في تجهيز السيرة الذاتية والتحضير للمقابلة"


@pytest.fixture(autouse=True)
def _fresh():
    cache.clear()
    gateway.invalidate()
    from apps.intelligence.circuit_breaker import CircuitBreaker, ai_circuit_breaker

    ai_circuit_breaker.__dict__.update(CircuitBreaker().__dict__)  # an earlier test may have left it open
    yield
    gateway.invalidate()


def _setup(monkeypatch, body, **route_kw):
    cred = AIProviderCredential.objects.create(provider="openai_compat", label="o", base_url="https://llm.example.test/v1",
                                               api_key="sk-FAKE-TEST-x1234567890", key_last4="7890", is_active=True)
    AIModelRoute.objects.create(task="chat", credential=cred, model_id="gpt-x", is_active=True, **route_kw)
    cfg = AIGatewayConfig.get()
    cfg.enabled = True
    cfg.save()
    monkeypatch.setattr(httpx, "request", lambda method, url, headers=None, json=None, timeout=None:
                        httpx.Response(200, json=body, request=httpx.Request(method, url)))


def test_arabic_estimate_is_higher_than_len_over_4_and_latin_is_unchanged():
    assert estimate_tokens(AR) > len(AR) // 4
    assert estimate_tokens(AR) >= int(len(AR) / 2.5)
    assert estimate_tokens("a" * 40) == 10
    assert estimate_tokens("") == 0 and estimate_tokens("a") == 1


@pytest.mark.django_db
def test_provider_usage_is_recorded_and_not_flagged(monkeypatch):
    _setup(monkeypatch, {"choices": [{"message": {"content": "ok"}}], "usage": {"prompt_tokens": 123, "completion_tokens": 45}})
    tally = start_tally()
    gateway.generate(LLMRequest(prompt="Hi", model="sonnet", operation="unit_test"))
    u = AIUsage.objects.get()
    assert (u.tokens_in, u.tokens_out, u.tokens_estimated) == (123, 45, False)
    assert (tally.tokens_in, tally.tokens_out, tally.estimated) == (123, 45, False)


@pytest.mark.django_db
def test_missing_usage_is_estimated_per_script_flagged_and_priced(monkeypatch):
    _setup(monkeypatch, {"choices": [{"message": {"content": AR}}]},
           cost_in_per_1k=Decimal("1"), cost_out_per_1k=Decimal("2"))
    tally = start_tally()
    gateway.generate(LLMRequest(prompt=AR, model="sonnet", operation="unit_test"))
    u = AIUsage.objects.get()
    assert u.tokens_estimated is True
    assert u.tokens_out == estimate_tokens(AR) > len(AR) // 4
    assert u.tokens_in == estimate_tokens(AR)
    assert u.cost_usd > 0  # the budget sees the spend
    assert tally.estimated is True and tally.total == u.tokens_in + u.tokens_out


def _rashid_turn(email, message, monkeypatch, body, system="SYSTEM " * 300):
    """Run RashidService.generate_response for real: model call through the gateway, fake HTTP provider only."""
    from unittest.mock import PropertyMock, patch

    from django.contrib.auth import get_user_model

    from apps.rashid.models import RashidConversation, RashidMessage, RashidUsage
    from apps.rashid.service import RashidService, bedrock_service

    _setup(monkeypatch, body)
    user = get_user_model().objects.create_user(email=email, password="TestPass123!", role="jobseeker")
    conv = RashidConversation.objects.create(user=user, mode="general")
    RashidMessage.objects.create(conversation=conv, role="user", content="earlier question " * 20)
    RashidMessage.objects.create(conversation=conv, role="assistant", content="earlier answer " * 20)
    svc = RashidService()
    with patch.object(type(bedrock_service), "is_available", new_callable=PropertyMock, return_value=True), \
            patch.object(RashidService, "_agent_supports_route", staticmethod(lambda: False)), \
            patch.object(RashidService, "get_system_prompt", lambda *a, **k: system):
        reply = svc.generate_response(conv, message)
    return reply, RashidUsage.objects.get(user=user).tokens_used, system


@pytest.mark.django_db
def test_real_rashid_path_feeds_the_cap_from_provider_usage_through_the_gateway(monkeypatch):
    body = {"choices": [{"message": {"content": "real answer"}}], "usage": {"prompt_tokens": 700, "completion_tokens": 80}}
    reply, used, _ = _rashid_turn("real@test.com", "hello", monkeypatch, body)
    assert reply == "real answer"
    assert used == 780  # the provider's own numbers, nothing patched on the tally
    assert AIUsage.objects.get(feature="rashid_chat").tokens_estimated is False


@pytest.mark.django_db
def test_real_rashid_path_without_provider_usage_estimates_system_prompt_history_and_reply(monkeypatch):
    body = {"choices": [{"message": {"content": AR}}]}
    reply, used, system = _rashid_turn("noreal@test.com", "hello", monkeypatch, body)
    row = AIUsage.objects.get(feature="rashid_chat")
    assert row.tokens_estimated is True
    assert used == row.tokens_in + row.tokens_out
    assert row.tokens_in >= estimate_tokens(system) + estimate_tokens("earlier answer " * 20)  # history is in the prompt
    assert used > estimate_tokens("hello") + estimate_tokens(reply)


@pytest.mark.django_db
def test_rashid_fallback_estimate_counts_system_prompt_history_and_reply(monkeypatch):
    from unittest.mock import PropertyMock, patch

    from django.contrib.auth import get_user_model

    from apps.rashid.models import RashidConversation, RashidMessage, RashidUsage
    from apps.rashid.service import RashidService, bedrock_service

    user = get_user_model().objects.create_user(email="fb2@test.com", password="TestPass123!", role="jobseeker")
    conv = RashidConversation.objects.create(user=user, mode="general")
    RashidMessage.objects.create(conversation=conv, role="assistant", content="earlier answer " * 20)
    system = "SYSTEM " * 300
    with patch.object(type(bedrock_service), "is_available", new_callable=PropertyMock, return_value=True), \
            patch.object(RashidService, "_invoke_bedrock", return_value=AR), \
            patch.object(RashidService, "get_system_prompt", lambda *a, **k: system):
        RashidService().generate_response(conv, "hello")  # no provider usage reaches the tally
    used = RashidUsage.objects.get(user=user).tokens_used
    assert used >= estimate_tokens(system) + estimate_tokens("earlier answer " * 20) + estimate_tokens(AR)


@pytest.mark.django_db
def test_failed_call_the_provider_billed_is_recorded_and_tallied(monkeypatch):
    from apps.intelligence.gateway.errors import AIProviderError

    _setup(monkeypatch, {"choices": [], "usage": {"prompt_tokens": 50, "completion_tokens": 0}},
           cost_in_per_1k=Decimal("1"))
    tally = start_tally()
    with pytest.raises(AIProviderError):
        gateway.generate(LLMRequest(prompt="Hi", model="sonnet", operation="unit_test"))
    u = AIUsage.objects.get()
    assert (u.ok, u.tokens_in, u.tokens_estimated) == (False, 50, False)
    assert u.cost_usd > 0
    assert tally.tokens_in == 50


@pytest.mark.django_db
def test_agent_run_without_usage_is_estimated_not_zero():
    from types import SimpleNamespace

    from apps.intelligence.gateway.agent_usage import record_run

    msgs = [SimpleNamespace(instructions="be kind", parts=[SimpleNamespace(content=AR, args=None)]),
            SimpleNamespace(instructions="", parts=[SimpleNamespace(content="answer", args=None)])]
    result = SimpleNamespace(usage=None, all_messages=lambda: msgs, output=AR)
    tally = start_tally()
    record_run(SimpleNamespace(model="bedrock:test-model"), result, task="chat", feature="rashid_agent")
    u = AIUsage.objects.get()
    assert u.tokens_estimated is True and u.tokens_in >= estimate_tokens(AR) and u.tokens_out == estimate_tokens(AR)
    assert tally.total == u.tokens_in + u.tokens_out

    AIUsage.objects.all().delete()
    real = SimpleNamespace(usage=SimpleNamespace(input_tokens=11, output_tokens=5), all_messages=lambda: msgs, output="x")
    record_run(SimpleNamespace(model="bedrock:test-model"), real, task="chat", feature="rashid_agent")
    u = AIUsage.objects.get()
    assert (u.tokens_in, u.tokens_out, u.tokens_estimated) == (11, 5, False)


@pytest.mark.django_db
def test_rashid_daily_cap_counts_provider_tokens_and_falls_back_to_the_arabic_estimate():
    from unittest.mock import PropertyMock, patch

    from django.contrib.auth import get_user_model

    from apps.intelligence.gateway.tokens import add_to_tally
    from apps.rashid.models import RashidConversation, RashidUsage
    from apps.rashid.service import RashidService, bedrock_service

    user = get_user_model().objects.create_user(email="tok@test.com", password="TestPass123!", role="jobseeker")
    conv = RashidConversation.objects.create(user=user, mode="general")

    def reported(self, *a, **k):  # the gateway recorded 900 in / 100 out for this reply
        add_to_tally(900, 100, False)
        return "real answer"

    with patch("apps.rashid.service.bedrock_service") as b, patch.object(RashidService, "_invoke_bedrock", reported):
        type(b).is_available = PropertyMock(return_value=True)
        RashidService().generate_response(conv, "hello")
    assert RashidUsage.objects.get(user=user).tokens_used == 1000

    user2 = get_user_model().objects.create_user(email="tok2@test.com", password="TestPass123!", role="jobseeker")
    conv2 = RashidConversation.objects.create(user=user2, mode="general")
    with patch("apps.rashid.service.bedrock_service") as b, patch.object(RashidService, "_invoke_bedrock", return_value=AR):
        type(b).is_available = PropertyMock(return_value=True)
        RashidService().generate_response(conv2, AR)
    # the fallback now counts the system prompt too, so the total is at least both Arabic texts at the Arabic rate
    assert RashidUsage.objects.get(user=user2).tokens_used >= 2 * estimate_tokens(AR) > 2 * (len(AR) // 4)

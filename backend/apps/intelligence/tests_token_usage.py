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
    yield
    gateway.invalidate()


def _setup(monkeypatch, body, **route_kw):
    cred = AIProviderCredential.objects.create(provider="openai_compat", label="o", base_url="https://llm.example.test/v1",
                                               api_key="sk-x1234567890", key_last4="7890", is_active=True)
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


@pytest.mark.django_db
def test_rashid_daily_cap_counts_provider_tokens_and_falls_back_to_the_arabic_estimate():
    from unittest.mock import PropertyMock, patch

    from django.contrib.auth import get_user_model

    from apps.intelligence.gateway.tokens import add_to_tally
    from apps.rashid.models import RashidConversation, RashidUsage
    from apps.rashid.service import RashidService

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
    assert RashidUsage.objects.get(user=user2).tokens_used == 2 * estimate_tokens(AR) > 2 * (len(AR) // 4)

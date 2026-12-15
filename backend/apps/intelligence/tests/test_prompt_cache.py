"""Spec 13 task 2 (R5): prompt-cache tokens in AIUsage, cache prices, and the cache marker behind `ai_prompt_cache`."""
from decimal import Decimal

import httpx
import pytest
from django.core.cache import cache
from django.utils import timezone

from apps.core.models import FeatureFlag
from apps.intelligence import gateway
from apps.intelligence.gateway import providers as gw
from apps.intelligence.llm_plugin import LLMRequest, LLMResponse
from apps.intelligence.models import AIGatewayConfig, AIModelPrice, AIModelRoute, AIProviderCredential, AIUsage

pytestmark = pytest.mark.django_db
KEY = "sk-CACHETESTKEY1234567890"
LONG_SYSTEM = "You are Rashid, a career coach. " * 200  # well over CACHE_MIN_CHARS


@pytest.fixture(autouse=True)
def _fresh():
    cache.clear()
    gateway.invalidate()
    yield
    gateway.invalidate()


class FakeHTTP:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, method, url, headers=None, json=None, timeout=None):
        self.calls.append({"url": url, "json": json})
        status, body = self.answers.pop(0)
        return httpx.Response(status, json=body, request=httpx.Request(method, url))


def _route(provider="anthropic", model="claude-cache-test", base="", **kw):
    cred = AIProviderCredential.objects.create(provider=provider, label=f"{provider}-{model}", base_url=base,
                                               api_key=KEY, key_last4=KEY[-4:], is_active=True)
    cfg = AIGatewayConfig.get()
    cfg.enabled = True
    cfg.save()
    return AIModelRoute.objects.create(task="chat", credential=cred, model_id=model, is_active=True, **kw)


def _switch(on: bool):
    FeatureFlag.objects.update_or_create(key="ai_prompt_cache", defaults={"label": "x", "is_enabled": on})


def _anthropic_answer(read=None, write=None, tin=100, tout=20):
    usage = {"input_tokens": tin, "output_tokens": tout}
    if read is not None:
        usage["cache_read_input_tokens"] = read
    if write is not None:
        usage["cache_creation_input_tokens"] = write
    return 200, {"content": [{"type": "text", "text": "ok"}], "usage": usage}


def _req(system=LONG_SYSTEM):
    return LLMRequest(prompt="Hi", model="sonnet", operation="unit_test", system_prompt=system)


def test_switch_is_seeded_off():
    assert FeatureFlag.objects.get(key="ai_prompt_cache").is_enabled is False


def test_switch_off_sends_the_system_prompt_as_plain_text(monkeypatch):
    _route()
    http = FakeHTTP([_anthropic_answer()])
    monkeypatch.setattr(httpx, "request", http)
    gateway.generate(_req())
    assert http.calls[0]["json"]["system"] == LONG_SYSTEM


def test_switch_on_marks_a_long_system_prompt_cacheable_but_not_a_short_one(monkeypatch):
    _switch(True)
    _route()
    http = FakeHTTP([_anthropic_answer(), _anthropic_answer()])
    monkeypatch.setattr(httpx, "request", http)
    gateway.generate(_req())
    block = http.calls[0]["json"]["system"]
    assert block == [{"type": "text", "text": LONG_SYSTEM, "cache_control": {"type": "ephemeral"}}]
    gateway.generate(_req(system="Short prompt."))
    assert http.calls[1]["json"]["system"] == "Short prompt."


def test_anthropic_cache_tokens_are_recorded_and_priced_from_the_price_list(monkeypatch):
    AIModelPrice.objects.create(provider="anthropic", model_id="claude-cache-test", input_per_1m=3, output_per_1m=15,
                                cache_read_per_1m=Decimal("0.3"), cache_write_per_1m=Decimal("3.75"),
                                effective_from=timezone.localdate())
    _route()
    monkeypatch.setattr(httpx, "request", FakeHTTP([_anthropic_answer(read=10000, write=2000, tin=1000, tout=100)]))
    gateway.generate(_req())
    u = AIUsage.objects.get()
    assert (u.cache_read_tokens, u.cache_write_tokens) == (10000, 2000)
    # 1000*3/1e6 + 100*15/1e6 + 10000*0.3/1e6 + 2000*3.75/1e6 = 0.003 + 0.0015 + 0.003 + 0.0075
    assert u.cost_usd == Decimal("0.015000")


def test_cache_tokens_without_a_listed_cache_price_are_never_cheaper_than_input(monkeypatch):
    _route(cost_in_per_1k=Decimal("0.003"), cost_out_per_1k=Decimal("0.015"))
    monkeypatch.setattr(httpx, "request", FakeHTTP([_anthropic_answer(read=1000, write=1000, tin=0, tout=0)]))
    gateway.generate(_req())
    # read at the input price, write at 1.25x: 0.003 + 0.00375
    assert AIUsage.objects.get().cost_usd == Decimal("0.006750")


def test_no_cache_fields_from_the_provider_leave_the_columns_empty(monkeypatch):
    _route()
    monkeypatch.setattr(httpx, "request", FakeHTTP([_anthropic_answer()]))
    gateway.generate(_req())
    u = AIUsage.objects.get()
    assert u.cache_read_tokens is None and u.cache_write_tokens is None


def test_openai_and_google_cached_tokens_are_recorded(monkeypatch):
    _route(provider="openai_compat", model="gpt-c", base="https://llm.example.test/v1")
    monkeypatch.setattr(httpx, "request", FakeHTTP([(200, {
        "choices": [{"message": {"content": "o"}}],
        "usage": {"prompt_tokens": 50, "completion_tokens": 5, "prompt_tokens_details": {"cached_tokens": 30}}})]))
    gateway.generate(_req())
    assert AIUsage.objects.get().cache_read_tokens == 30
    AIUsage.objects.all().delete()
    AIModelRoute.objects.all().delete()
    gateway.invalidate()
    _route(provider="google", model="gem-c")
    monkeypatch.setattr(httpx, "request", FakeHTTP([(200, {
        "candidates": [{"content": {"parts": [{"text": "g"}]}}],
        "usageMetadata": {"promptTokenCount": 40, "candidatesTokenCount": 2, "cachedContentTokenCount": 25}})]))
    gateway.generate(_req())
    u = AIUsage.objects.get()
    assert u.cache_read_tokens == 25 and u.cache_write_tokens is None


def test_bad_metadata_never_breaks_the_usage_row():
    from apps.intelligence.gateway import usage

    assert usage._cache_tokens(LLMResponse(content="", model="m", metadata={"cache_read_tokens": "x"}),
                               "cache_read_tokens") is None
    assert usage._cache_tokens(None, "cache_read_tokens") is None
    assert gw._cache_meta(None, None) == {}
    assert gw._cache_meta(-3, 4) == {"cache_read_tokens": 0, "cache_write_tokens": 4}

"""Spec 13 R5: semantic cache, auto route and the cost-lever panel."""
import importlib
from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache

from apps.core.models import FeatureFlag
from apps.intelligence import gateway
from apps.intelligence.gateway.embeddings import EmbedResult
from apps.intelligence.llm_plugin import LLMRequest, LLMResponse
from apps.intelligence.models import (
    AIGatewayConfig, AIModelPrice, AIModelRoute, AIProviderCredential, AISemanticCacheEntry,
    AISemanticCacheHit, AIUsage,
)

resolve_mod = importlib.import_module("apps.intelligence.gateway.resolve")

pytestmark = pytest.mark.django_db
User = get_user_model()


class _Fake:
    def __init__(self):
        self.calls = []

    def complete(self, route, request):
        self.calls.append((route, request))
        return LLMResponse(content="answer", model=route.model_id, tokens_in=10, tokens_out=5, cost_usd=0.01)


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    cache.clear()
    gateway.invalidate()
    fake = _Fake()
    monkeypatch.setitem(gateway.PROVIDERS, "openai_compat", fake)
    yield fake
    cache.clear()
    gateway.invalidate()


def _route(model="m", task="fast", cin="0.1", cout="0.2", max_tokens=None):
    cred = AIProviderCredential.objects.filter(provider="openai_compat").first() or \
        AIProviderCredential.objects.create(provider="openai_compat", label="t", is_active=True)
    return AIModelRoute.objects.create(task=task, credential=cred, model_id=model,
                                       cost_in_per_1k=Decimal(cin), cost_out_per_1k=Decimal(cout),
                                       max_tokens=max_tokens, is_active=True)


def _flag(key, on=True):
    flag, _ = FeatureFlag.objects.get_or_create(key=key, defaults={"label": key})
    flag.is_enabled = on
    flag.save()


def _embedding(vector):
    return EmbedResult([vector], "fake", "openai_compat", len(vector), 1, 0.0)


def test_semantic_cache_is_per_user_and_records_savings(_fresh, monkeypatch):
    user = User.objects.create_user(email="cache1@example.test", password=None)
    other = User.objects.create_user(email="cache2@example.test", password=None)
    _route()
    AIGatewayConfig.objects.create(enabled=True)
    _flag("ai_semantic_cache")
    gateway.invalidate()
    monkeypatch.setattr(gateway, "embed", lambda *a, **k: _embedding([1.0, 0.0]))
    prompt = "How do I write a CV? " + "x" * 450

    first = gateway.generate(LLMRequest(prompt=prompt, task="fast", user_id=user.pk), feature="rashid_chat")
    assert first.content == "answer" and len(_fresh.calls) == 1
    assert AISemanticCacheEntry.objects.filter(user=user).count() == 1

    second = gateway.generate(LLMRequest(prompt=prompt, task="fast", user_id=user.pk), feature="rashid_chat")
    assert second.metadata.get("semantic_cache") is True
    assert len(_fresh.calls) == 1  # no provider call
    assert AISemanticCacheHit.objects.count() == 1

    gateway.generate(LLMRequest(prompt=prompt, task="fast", user_id=other.pk), feature="rashid_chat")
    assert len(_fresh.calls) == 2  # another user never sees the first user's answer


def test_auto_route_uses_the_cheapest_text_route(_fresh):
    _route("expensive", task="chat", cin="2", cout="4")
    _route("cheap", task="fast", cin="0.1", cout="0.2")
    AIGatewayConfig.objects.create(enabled=True)
    _flag("ai_auto_route")
    resolve_mod.invalidate()

    assert resolve_mod.resolve("chat").model_id == "cheap"
    assert resolve_mod.resolve("chat").task == "chat"
    assert resolve_mod.resolve("fast").model_id == "cheap"


def test_savings_come_from_usage_and_prices(_fresh):
    from apps.intelligence import levers

    AIModelPrice.objects.create(provider="openai_compat", model_id="m", input_per_1m=1000,
                                output_per_1m=2000, cache_read_per_1m=100, cache_write_per_1m=1250,
                                batch_discount=Decimal("0.5"), effective_from=date.today())
    route = _route("m", task="fast", cin="0.1", cout="0.2", max_tokens=100)
    _route("m", task="chat", cin="1", cout="2")
    AIGatewayConfig.objects.create(enabled=True)
    _flag("ai_auto_route")
    resolve_mod.invalidate()
    AIUsage.objects.create(provider="openai_compat", model_id="m", task="fast", feature="rashid_chat",
                           tokens_in=1000, tokens_out=1000, cache_read_tokens=1000, cache_write_tokens=0,
                           cost_usd=Decimal("3"))
    AIUsage.objects.create(provider="openai_compat", model_id="m", task="fast", feature="rashid_chat",
                           tokens_in=1000, tokens_out=0, cost_usd=Decimal("1"), source="batch")
    AIUsage.objects.create(provider="openai_compat", model_id="m", task="fast", feature="job_summary",
                           tokens_in=1000, tokens_out=0, cost_usd=Decimal("1"))

    totals = levers.savings()

    assert totals["prompt_cache"] == Decimal("0.9000")
    assert totals["auto_route"] == Decimal("4.5000")
    assert totals["batch"] == Decimal("0.5000")
    assert totals["max_tokens"] == Decimal("0.1400")
    assert route.max_tokens == 100


def test_admin_can_toggle_a_lever_and_set_max_tokens(client):
    from django.urls import reverse

    boss = User.objects.create_user(email="lever-boss@example.test", password=None)
    boss.is_staff, boss.is_superuser = True, True
    boss.save(update_fields=["is_staff", "is_superuser"])
    client.force_login(boss)
    route = _route("m", task="fast")
    AIGatewayConfig.objects.create(enabled=True)
    _flag("ai_auto_route", on=False)
    cache.clear()
    base = {"reason": "test lever"}

    page = client.get(reverse("admin:ai_config"))
    assert page.status_code == 200
    assert b"Cost levers" in page.content or "وسائل خفض التكلفة".encode() in page.content

    r = client.post(reverse("admin:ai_config"), {**base, "action": "toggle_lever", "lever": "ai_auto_route"})
    assert r.status_code == 302
    assert FeatureFlag.objects.get(key="ai_auto_route").is_enabled is True

    r = client.post(
        reverse("admin:ai_config"),
        {**base, "action": "save_max_tokens", "route_id": route.pk, "max_tokens": "512"},
    )
    assert r.status_code == 302
    route.refresh_from_db()
    assert route.max_tokens == 512

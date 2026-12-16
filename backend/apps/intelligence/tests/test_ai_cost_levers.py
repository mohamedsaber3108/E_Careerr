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
                           tokens_in=1000, tokens_out=0, cost_usd=Decimal("0.5"), source="batch")
    AIUsage.objects.create(provider="openai_compat", model_id="m", task="fast", feature="job_summary",
                           tokens_in=1000, tokens_out=0, cost_usd=Decimal("1"))

    totals = levers.savings()

    assert totals["prompt_cache"] == Decimal("0.9000")
    assert totals["auto_route"] == Decimal("4.5000")
    assert totals["batch"] == Decimal("0.5000")
    assert totals["batch_potential"] == Decimal("0.5000")
    assert totals["semantic_cache"] == Decimal("0")
    assert totals["max_tokens"] == Decimal("0.1800")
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

    r = client.post(reverse("admin:ai_config"),
                    {**base, "action": "toggle_lever", "lever": "ai_auto_route", "enabled": "1"})
    assert r.status_code == 302
    assert FeatureFlag.objects.get(key="ai_auto_route").is_enabled is True
    # Posting the same value again must not flip it back.
    client.post(reverse("admin:ai_config"),
                {**base, "action": "toggle_lever", "lever": "ai_auto_route", "enabled": "1"})
    assert FeatureFlag.objects.get(key="ai_auto_route").is_enabled is True
    client.post(reverse("admin:ai_config"),
                {**base, "action": "toggle_lever", "lever": "ai_auto_route", "enabled": "0"})
    assert FeatureFlag.objects.get(key="ai_auto_route").is_enabled is False

    r = client.post(
        reverse("admin:ai_config"),
        {**base, "action": "save_max_tokens", "route_id": route.pk, "max_tokens": "512"},
    )
    assert r.status_code == 302
    route.refresh_from_db()
    assert route.max_tokens == 512


# ── semantic cache lookup rules ──────────────────────────────────────────────────
def _cache_setup(monkeypatch, vectors, on=True):
    """Enable the cache and make the fake embedder return the given vectors in order."""
    _route()
    AIGatewayConfig.objects.create(enabled=True)
    _flag("ai_semantic_cache", on=on)
    gateway.invalidate()
    queue = list(vectors)
    monkeypatch.setattr(gateway, "embed", lambda *a, **k: _embedding(queue.pop(0) if len(queue) > 1 else queue[0]))


def _ask(user, prompt, feature="rashid_chat", system=""):
    return gateway.generate(LLMRequest(prompt=prompt, system_prompt=system, task="fast", user_id=user.pk),
                            feature=feature)


def test_near_match_hits_for_allow_listed_feature(_fresh, monkeypatch):
    user = User.objects.create_user(email="near1@example.test", password=None)
    _cache_setup(monkeypatch, [[1.0, 0.0], [0.9999, 0.01]])
    _ask(user, "Please review my CV summary. " + "a" * 450)
    entry = AISemanticCacheEntry.objects.get(user=user)
    assert entry.shape_sha256 and entry.shape_sha256 != entry.prompt_sha256

    second = _ask(user, "Please review my CV summary! " + "a" * 450)  # different text, same shape
    assert second.metadata.get("semantic_cache") is True
    assert len(_fresh.calls) == 1


def test_near_match_never_crosses_system_prompt_or_vector_distance(_fresh, monkeypatch):
    user = User.objects.create_user(email="near2@example.test", password=None)
    _cache_setup(monkeypatch, [[1.0, 0.0], [1.0, 0.0], [0.0, 1.0]])
    base = "Please review my CV summary. " + "a" * 450
    _ask(user, base, system="be brief")
    _ask(user, base + "?", system="be verbose")  # same vector but another system prompt: miss
    assert len(_fresh.calls) == 2
    _ask(user, base + "??", system="be brief")  # same shape, orthogonal vector: miss
    assert len(_fresh.calls) == 3
    assert AISemanticCacheHit.objects.count() == 0


def test_other_features_only_get_exact_hits(_fresh, monkeypatch):
    user = User.objects.create_user(email="near3@example.test", password=None)
    _cache_setup(monkeypatch, [[1.0, 0.0]])
    _ask(user, "Summarise this posting. " + "b" * 450, feature="job_summary")
    _ask(user, "Summarise this posting! " + "b" * 450, feature="job_summary")
    assert len(_fresh.calls) == 2  # not allow-listed: no near match
    _ask(user, "Summarise this posting. " + "b" * 450, feature="job_summary")
    assert len(_fresh.calls) == 2  # exact repeat still hits


def test_flag_off_and_short_prompts_skip_the_cache(_fresh, monkeypatch):
    user = User.objects.create_user(email="near4@example.test", password=None)
    _cache_setup(monkeypatch, [[1.0, 0.0]], on=False)
    _ask(user, "long " + "c" * 450)
    assert AISemanticCacheEntry.objects.count() == 0
    _flag("ai_semantic_cache", on=True)
    cache.clear()
    _ask(user, "short prompt")
    assert AISemanticCacheEntry.objects.count() == 0


def test_purge_removes_only_expired_entries(_fresh):
    from datetime import timedelta

    from django.utils import timezone

    from apps.intelligence import semantic_cache

    user = User.objects.create_user(email="purge@example.test", password=None)
    now = timezone.now()
    for sha, delta in ("old", -1), ("new", 1):
        AISemanticCacheEntry.objects.create(user=user, task="fast", feature="rashid_chat", prompt_sha256=sha,
                                            response="r", expires_at=now + timedelta(days=delta))
    assert semantic_cache.purge_expired() == 1
    assert list(AISemanticCacheEntry.objects.values_list("prompt_sha256", flat=True)) == ["new"]


def test_semantic_saving_is_net_of_embedding_cost(_fresh):
    from django.utils import timezone

    from apps.intelligence import levers

    user = User.objects.create_user(email="net@example.test", password=None)
    entry = AISemanticCacheEntry.objects.create(
        user=user, task="fast", feature="rashid_chat", prompt_sha256="x", response="r",
        cost_usd=Decimal("0.30"), expires_at=timezone.now())
    AISemanticCacheHit.objects.create(entry=entry, user=user, saved_usd=Decimal("0.30"))
    AIUsage.objects.create(provider="openai_compat", model_id="emb", task="embeddings",
                           feature="semantic_cache", tokens_in=10, tokens_out=0, cost_usd=Decimal("0.05"))
    assert levers.savings()["semantic_cache"] == Decimal("0.2500")


def test_auto_route_keeps_each_tasks_own_settings(_fresh):
    chat = _route("expensive", task="chat", cin="2", cout="4", max_tokens=300)
    chat.temperature = 0.7
    chat.timeout_s = 77
    chat.save()
    _route("cheap", task="fast", cin="0.1", cout="0.2", max_tokens=50)
    AIGatewayConfig.objects.create(enabled=True)
    _flag("ai_auto_route")
    resolve_mod.invalidate()

    resolved = resolve_mod.resolve("chat")

    assert resolved.model_id == "cheap"
    assert (resolved.max_tokens, resolved.temperature, resolved.timeout_s) == (300, 0.7, 77)
    assert resolved.route_id == chat.pk
    assert resolved.cost_in_per_1k == Decimal("0.1")


def test_toggle_lever_refreshes_the_resolver(client):
    from django.urls import reverse

    boss = User.objects.create_user(email="lever-boss2@example.test", password=None)
    boss.is_staff, boss.is_superuser = True, True
    boss.save(update_fields=["is_staff", "is_superuser"])
    client.force_login(boss)
    _route("expensive", task="chat", cin="2", cout="4")
    _route("cheap", task="fast", cin="0.1", cout="0.2")
    AIGatewayConfig.objects.create(enabled=True)
    _flag("ai_auto_route", on=False)
    resolve_mod.invalidate()
    assert resolve_mod.resolve("chat").model_id == "expensive"  # warms the resolver cache

    client.post(reverse("admin:ai_config"), {"reason": "x", "action": "toggle_lever",
                                             "lever": "ai_auto_route", "enabled": "1"})

    assert resolve_mod.resolve("chat").model_id == "cheap"


def test_auto_route_saving_is_potential_while_the_lever_is_off(_fresh):
    from apps.intelligence import levers

    AIModelPrice.objects.create(provider="openai_compat", model_id="m", input_per_1m=1000,
                                output_per_1m=2000, effective_from=date.today())
    _route("m", task="chat", cin="1", cout="2")
    _route("cheap", task="fast", cin="0.1", cout="0.2")
    AIGatewayConfig.objects.create(enabled=True)
    _flag("ai_auto_route", on=False)
    resolve_mod.invalidate()
    AIUsage.objects.create(provider="openai_compat", model_id="m", task="chat", feature="rashid_chat",
                           tokens_in=1000, tokens_out=1000, cost_usd=Decimal("3"))

    totals = levers.savings()

    assert totals["auto_route"] == Decimal("0")
    assert totals["auto_route_potential"] > Decimal("0")

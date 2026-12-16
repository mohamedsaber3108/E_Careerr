"""Spec 13 R4: plan and user-daily limits, cheaper-answer degradation, EN/AR notes."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone

from apps.intelligence import gateway
from apps.intelligence.gateway import budget, limits
from apps.intelligence.llm_plugin import LLMRequest, LLMResponse
from apps.intelligence.models import AIBudget, AIGatewayConfig, AIModelRoute, AIProviderCredential, AIUsage
from apps.payments.models_catalogue import Plan
from apps.payments.models_subscriptions import Subscription

pytestmark = pytest.mark.django_db
User = get_user_model()


class _Fake:
    def __init__(self):
        self.calls = []

    def complete(self, route, request):
        self.calls.append((route, request))
        return LLMResponse(content="ok", model=route.model_id, tokens_in=10, tokens_out=5)


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    cache.clear()
    gateway.invalidate()
    fake = _Fake()
    monkeypatch.setitem(gateway.PROVIDERS, "openai_compat", fake)
    yield fake
    cache.clear()
    gateway.invalidate()


def _user_with_plan(slug="pro"):
    user = User.objects.create_user(email=f"limit-{slug}@example.test", password=None)
    plan = Plan.objects.create(slug=slug, name_en=slug)
    Subscription.objects.create(subject_type="user", subject_id=str(user.pk), plan=plan, status="active",
                                current_period_end=timezone.now() + timedelta(days=30))
    return user, plan


def _route(model, task="chat", cin="1", cout="2", max_tokens=None, is_active=True):
    cred = AIProviderCredential.objects.filter(provider="openai_compat").first() or \
        AIProviderCredential.objects.create(provider="openai_compat", label="test", is_active=True)
    return AIModelRoute.objects.create(task=task, credential=cred, model_id=model, cost_in_per_1k=Decimal(cin),
                                       cost_out_per_1k=Decimal(cout), max_tokens=max_tokens, is_active=is_active)


def _spend(user, usd):
    AIUsage.objects.create(user=user, task="chat", feature="rashid_chat", provider="openai_compat",
                           cost_usd=Decimal(usd))
    cache.clear()


def test_plan_budget_degrades_to_a_cheaper_route_and_shorter_answer(_fresh):
    user, plan = _user_with_plan()
    _route("big", cin="1", cout="2")
    cheap = _route("small", task="fast", cin="0.1", cout="0.2")
    AIGatewayConfig.objects.create(enabled=True)
    AIBudget.objects.create(scope="plan", feature_key=plan.slug, monthly_limit_usd=Decimal("1"))
    _spend(user, "1.50")
    gateway.invalidate()

    out = gateway.generate(LLMRequest(prompt="hi", task="chat", max_tokens=1000, user_id=user.pk),
                           feature="rashid_chat")

    assert out.metadata["budget_degraded"] == "plan"
    route, request = _fresh.calls[-1]
    assert route.route_id == cheap.pk and route.model_id == "small"
    assert route.max_tokens == 256 and request.max_tokens == 256


def test_plan_budget_refuses_with_upgrade_note_when_no_cheaper_answer_exists():
    user, plan = _user_with_plan("pro2")
    _route("small", cin="1", cout="2", max_tokens=64)
    AIGatewayConfig.objects.create(enabled=True)
    AIBudget.objects.create(scope="plan", feature_key=plan.slug, monthly_limit_usd=Decimal("1"))
    _spend(user, "2")
    gateway.invalidate()

    with pytest.raises(gateway.AIBudgetExceeded) as caught:
        gateway.generate(LLMRequest(prompt="hi", task="chat", max_tokens=32, user_id=user.pk),
                         feature="rashid_chat")

    assert caught.value.scope == f"plan:{plan.slug}"
    assert "Upgrade your plan" in caught.value.notes["en"]
    assert "رقِّ" in caught.value.notes["ar"]


def test_user_daily_limit_gets_the_come_back_tomorrow_note():
    user, _plan = _user_with_plan("pro3")
    AIBudget.objects.create(scope="user_daily", feature_key=str(user.pk), monthly_limit_usd=Decimal("0"),
                            daily_limit_usd=Decimal("0.50"))
    _spend(user, "1")
    hit = limits.hit_for(user.pk)
    assert hit["kind"] == "user_daily" and "Come back tomorrow" in hit["notes"]["en"]
    assert limits.note_for(user.pk, "ar").startswith("لقد بلغت")


def test_soft_limit_does_not_stop_or_degrade():
    user, plan = _user_with_plan("pro4")
    _route("big", cin="1", cout="2")
    AIGatewayConfig.objects.create(enabled=True)
    AIBudget.objects.create(scope="plan", feature_key=plan.slug, monthly_limit_usd=Decimal("1"), hard_stop=False)
    _spend(user, "2")
    gateway.invalidate()
    assert limits.hit_for(user.pk) is None
    out = gateway.generate(LLMRequest(prompt="hi", task="chat", user_id=user.pk), feature="rashid_chat")
    assert "budget_degraded" not in out.metadata


def test_user_daily_budget_row_shows_that_users_spend():
    from apps.intelligence.config_views import _budget_row

    user, _plan = _user_with_plan("pro5")
    b = AIBudget.objects.create(scope="user_daily", feature_key=str(user.pk), monthly_limit_usd=Decimal("0"),
                                daily_limit_usd=Decimal("1"))
    _spend(user, "0.25")
    row = _budget_row(b)
    assert Decimal(row["spent_usd"]) == Decimal("0.25") and Decimal(row["spent_today_usd"]) == Decimal("0.25")


def test_limit_note_falls_back_to_the_general_note():
    user, _plan = _user_with_plan("pro6")
    assert limits.note_for(user.pk, "en") == budget.LIMIT_NOTE["en"]


def test_admin_can_save_plan_and_user_daily_budgets(client):
    from django.urls import reverse

    boss = User.objects.create_user(email="budget-boss@example.test", password=None)
    boss.is_staff, boss.is_superuser = True, True
    boss.save(update_fields=["is_staff", "is_superuser"])
    client.force_login(boss)
    Plan.objects.create(slug="pro", name_en="Pro")
    base = {"action": "save_budget", "reason": "set plan allowance", "hard_stop": "on"}
    r = client.post(reverse("admin:ai_config"),
                    {**base, "scope": "plan", "feature_key": "pro", "monthly_limit_usd": "10",
                     "daily_limit_usd": "1"})
    assert r.status_code == 302
    assert AIBudget.objects.get(scope="plan", feature_key="pro").monthly_limit_usd == Decimal("10")
    user = User.objects.create_user(email="budget-target@example.test", password=None)
    r = client.post(reverse("admin:ai_config"),
                    {**base, "scope": "user_daily", "feature_key": str(user.pk), "monthly_limit_usd": "",
                     "daily_limit_usd": "0.50"})
    assert r.status_code == 302
    b = AIBudget.objects.get(scope="user_daily", feature_key=str(user.pk))
    assert b.daily_limit_usd == Decimal("0.50") and b.monthly_limit_usd == 0


def test_user_daily_needs_a_daily_limit():
    from apps.intelligence.config_views import _budget_row

    user = User.objects.create_user(email="budget-daily-missing@example.test", password=None)
    b = AIBudget.objects.create(scope="user_daily", feature_key=str(user.pk), monthly_limit_usd=Decimal("0"))
    assert _budget_row(b)["daily_limit_usd"] is None
    assert limits.hit_for(user.pk) is None  # no daily limit: nothing to enforce


def test_degraded_answer_uses_the_cheaper_route(_fresh):
    user, plan = _user_with_plan("pro7")
    _route("big", cin="1", cout="2")
    _route("small", task="fast", cin="0.1", cout="0.2")
    AIGatewayConfig.objects.create(enabled=True)
    AIBudget.objects.create(scope="plan", feature_key=plan.slug, monthly_limit_usd=Decimal("1"))
    _spend(user, "2")
    gateway.invalidate()

    outcome = limits.degraded_answer(user.pk, "How do I write a CV?", "en")

    assert hasattr(outcome, "content") and outcome.content == "ok"
    assert outcome.metadata["budget_degraded"] == "plan"
    assert _fresh.calls[-1][0].model_id == "small"


def test_degraded_answer_returns_the_limit_when_no_cheaper_route():
    user, plan = _user_with_plan("pro8")
    _route("small", cin="1", cout="2", max_tokens=64)
    AIGatewayConfig.objects.create(enabled=True)
    AIBudget.objects.create(scope="plan", feature_key=plan.slug, monthly_limit_usd=Decimal("1"))
    _spend(user, "2")
    gateway.invalidate()

    outcome = limits.degraded_answer(user.pk, "Hi", "en")

    assert isinstance(outcome, gateway.AIBudgetExceeded)
    assert "Upgrade your plan" in outcome.notes["en"]


def test_rashid_service_at_a_plan_limit_gets_the_degraded_answer(_fresh, monkeypatch):
    from apps.rashid.models import RashidConversation
    from apps.rashid.service import RashidService

    user, plan = _user_with_plan("pro9")
    _route("big", cin="1", cout="2")
    _route("small", task="fast", cin="0.1", cout="0.2")
    AIGatewayConfig.objects.create(enabled=True)
    AIBudget.objects.create(scope="plan", feature_key=plan.slug, monthly_limit_usd=Decimal("1"))
    _spend(user, "2")
    gateway.invalidate()
    conv = RashidConversation.objects.create(user=user, mode="general")
    monkeypatch.setattr(RashidService, "_invoke_bedrock",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("agent must not run")))

    assert RashidService().generate_response(conv, "How do I write a CV?") == "ok"


def test_chat_view_at_a_plan_limit_returns_the_degraded_answer(_fresh):
    from rest_framework.test import APIClient

    from apps.core.models import FeatureFlag

    FeatureFlag.objects.update_or_create(key="rashid", defaults={"label": "Rashid", "is_enabled": True})
    user, plan = _user_with_plan("pro10")
    _route("big", cin="1", cout="2")
    _route("small", task="fast", cin="0.1", cout="0.2")
    AIGatewayConfig.objects.create(enabled=True)
    AIBudget.objects.create(scope="plan", feature_key=plan.slug, monthly_limit_usd=Decimal("1"))
    _spend(user, "2")
    gateway.invalidate()
    client = APIClient()
    client.force_authenticate(user)

    body = client.post("/api/v1/intelligence/rashid/chat/", {"message": "Hello"}, format="json").json()
    body = body.get("data", body)
    assert body["ai_status"] == "degraded" and body["response"] == "ok"


def test_user_daily_zero_blocks_and_null_daily_is_ignored():
    user = User.objects.create_user(email="zero-limit@example.test", password=None)
    AIBudget.objects.create(scope="user_daily", feature_key=str(user.pk), monthly_limit_usd=Decimal("0"),
                            daily_limit_usd=Decimal("0"))
    assert limits.hit_for(user.pk)["kind"] == "user_daily"
    b = AIBudget.objects.get(scope="user_daily", feature_key=str(user.pk))
    b.daily_limit_usd = None
    b.save()
    assert limits.hit_for(user.pk) is None


def test_failed_plan_lookup_fails_closed(monkeypatch):
    user, plan = _user_with_plan("pro11")
    AIBudget.objects.create(scope="plan", feature_key=plan.slug, monthly_limit_usd=Decimal("1"))
    _spend(user, "2")
    from apps.payments import entitlements

    monkeypatch.setattr(entitlements, "plan_for", lambda subject: (_ for _ in ()).throw(RuntimeError("db down")))
    assert limits.hit_for(user.pk)["kind"] == "plan"


def test_budget_delete_clears_the_cached_limit():
    user, plan = _user_with_plan("pro12")
    b = AIBudget.objects.create(scope="plan", feature_key=plan.slug, monthly_limit_usd=Decimal("1"))
    _spend(user, "2")
    assert limits.hit_for(user.pk)["kind"] == "plan"
    b.delete()
    assert limits.hit_for(user.pk) is None


def test_usage_record_clears_the_user_spend_cache():
    from apps.intelligence.gateway import usage
    from apps.intelligence.gateway.providers import ResolvedRoute

    user, plan = _user_with_plan("pro13")
    AIBudget.objects.create(scope="plan", feature_key=plan.slug, monthly_limit_usd=Decimal("1"))
    AIUsage.objects.create(user=user, task="chat", feature="rashid_chat", provider="openai_compat",
                           cost_usd=Decimal("0.50"))
    assert limits.hit_for(user.pk) is None  # caches 0.50

    route = ResolvedRoute(provider="openai_compat", model_id="m", cost_in_per_1k=Decimal("1"),
                          cost_out_per_1k=Decimal("2"))
    usage.record(route=route, task="chat", feature="rashid_chat", user_id=user.pk,
                 response=LLMResponse(content="x", model="m", tokens_in=10, tokens_out=10, cost_usd=1.0))

    assert limits.hit_for(user.pk)["kind"] == "plan"


def test_plan_row_has_no_fake_spent_values():
    from apps.intelligence.config_views import _budget_row

    b = AIBudget.objects.create(scope="plan", feature_key="pro", monthly_limit_usd=Decimal("10"))
    row = _budget_row(b)
    assert row["spent_usd"] is None and row["spent_today_usd"] is None and row["remaining_usd"] is None


def test_soft_plan_limit_warns_from_plan_totals_without_blocking():
    from apps.core.models import AdminNotification
    from apps.intelligence.models import AICostDaily

    user, plan = _user_with_plan("pro14")
    AIBudget.objects.create(scope="plan", feature_key=plan.slug, monthly_limit_usd=Decimal("1"),
                            hard_stop=False)
    AICostDaily.objects.create(day=timezone.now().date(), user=user, plan=plan.slug, feature="rashid_chat",
                               task="chat", model_id="m", cost_usd=Decimal("2"))

    assert limits.hit_for(user.pk) is None
    keys = AdminNotification.objects.filter(dedupe_key__startswith=f"ai:budget:{plan.slug}:").values_list(
        "dedupe_key", flat=True)
    assert keys and all(f":user:{user.pk}" not in k for k in keys)

"""Spec 01b budgets: one admin alert at 80% and at 100% per period (month, today's share), not one per call;
at 100% people get the no-model answer with an EN/AR 'AI limit reached' note, never a 500."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import AdminNotification, FeatureFlag
from apps.intelligence import gateway
from apps.intelligence.gateway import budget
from apps.intelligence.models import AIBudget, AIUsage

User = get_user_model()


@pytest.fixture(autouse=True)
def _fresh():
    cache.clear()
    gateway.invalidate()


def _spend(usd, feature="rashid_agent", days_ago=0):
    row = AIUsage.objects.create(task="chat", feature=feature, provider="bedrock", cost_usd=Decimal(usd))
    if days_ago:
        AIUsage.objects.filter(pk=row.pk).update(created_at=timezone.now() - timedelta(days=days_ago))
    cache.clear()


def _alerts():
    return list(AdminNotification.objects.filter(dedupe_key__startswith="ai:budget:").values_list("dedupe_key", "count"))


@pytest.mark.django_db
def test_80_and_100_percent_alerts_are_raised_once_each_not_per_call():
    AIBudget.objects.create(scope="global", monthly_limit_usd=Decimal("30.00"), hard_stop=True)  # ~1 USD a day
    now = timezone.now()
    days_ago = 1 if now.day > 1 else 0
    _spend("20", days_ago=days_ago)  # spent earlier this month: 67% of the month, not today
    budget.check("cv_parsing")
    if days_ago:  # on the 1st that spend is also today's, so the daily alert would already fire
        assert _alerts() == []
    _spend("0.85")  # today: 85% of today's share, month 69%
    for _ in range(5):
        budget.check("cv_parsing")
    keys = dict(_alerts())
    day80 = [k for k in keys if ":day:80:" in k]
    assert len(day80) == 1 and keys[day80[0]] == 1  # raised once, not five times
    assert not [k for k in keys if ":month:" in k]
    _spend("4")  # month 82%, today over 100%
    budget.check("cv_parsing")
    budget.check("cv_parsing")
    keys = dict(_alerts())
    assert len([k for k in keys if ":month:80:" in k]) == 1 and len([k for k in keys if ":day:100:" in k]) == 1
    _spend("10")  # month over 100%: the stop
    with pytest.raises(gateway.AIBudgetExceeded):
        budget.check("cv_parsing")
    with pytest.raises(gateway.AIBudgetExceeded):
        budget.check("cv_parsing")
    keys = dict(_alerts())
    m100 = [k for k in keys if ":month:100:" in k]
    assert len(m100) == 1 and keys[m100[0]] == 1
    assert AdminNotification.objects.get(dedupe_key=m100[0]).severity == "high"
    assert all(c == 1 for c in keys.values())


@pytest.mark.django_db
def test_a_soft_budget_alerts_but_never_stops():
    AIBudget.objects.create(scope="feature", feature_key="cover_letter", monthly_limit_usd=Decimal("1"), hard_stop=False)
    _spend("2", feature="cover_letter")
    budget.check("cover_letter")  # no exception
    assert any(":month:100:" in k for k, _ in _alerts())
    assert budget.reached("cover_letter") is False


@pytest.mark.django_db
def test_rashid_conversation_at_the_limit_gets_the_knowledge_answer_with_the_note():
    from apps.rashid.admin_views import ensure_collections
    from apps.rashid.brain import knowledge
    from apps.rashid.models import KnowledgeCollection, RashidConversation
    from apps.rashid.service import RashidService

    for k in ("rashid", "rashid_brain"):
        FeatureFlag.objects.update_or_create(key=k, defaults={"label": k, "is_enabled": True})
    ensure_collections()
    knowledge.create_document(collection=KnowledgeCollection.objects.get(kind="cv_guides"), title="CV length",
                              content="Keep a CV to one page for under ten years of experience.", language="en")
    AIBudget.objects.create(scope="global", monthly_limit_usd=Decimal("1"), hard_stop=True)
    _spend("2")
    user = User.objects.create_user(email="limit-user@example.test", password=None, role="jobseeker")
    conv = RashidConversation.objects.create(user=user, mode="general")
    c = APIClient()
    c.force_authenticate(user)
    with patch.object(RashidService, "_invoke_bedrock", side_effect=AssertionError("no model at the limit")):
        r = c.post(f"/api/v1/rashid/conversations/{conv.pk}/send_message/", {"message": "How long should my CV be?"},
                   format="json")
        ar = RashidService().generate_response(conv, "كم صفحة السيرة الذاتية؟")
    assert r.status_code == 200, r.content
    text = r.json()["data"]["assistant_response"]
    assert text.startswith(budget.LIMIT_NOTE["en"]) and "one page" in text
    assert ar.startswith(budget.LIMIT_NOTE["ar"])
    with patch("apps.intelligence.agent.get_rashid_agent", side_effect=AssertionError("no model at the limit")):
        r2 = c.post("/api/v1/intelligence/rashid/chat/", {"message": "How long should my CV be?"}, format="json")
    assert r2.status_code == 200, r2.content
    body = r2.json().get("data", r2.json())
    assert body["ai_status"] == "budget_reached" and body["response"].startswith(budget.LIMIT_NOTE["en"])
    assert "one page" in body["response"]


@pytest.mark.django_db
def test_other_ai_features_get_the_bilingual_limit_note_not_a_500(monkeypatch):
    from apps.intelligence import service as service_module
    from apps.intelligence.circuit_breaker import CircuitBreaker
    from apps.intelligence.llm_plugin import LLMRequest

    monkeypatch.setattr(service_module, "ai_circuit_breaker", CircuitBreaker())
    AIBudget.objects.create(scope="global", monthly_limit_usd=Decimal("1"), hard_stop=True)
    _spend("2")
    out = service_module.AIService().generate(LLMRequest(prompt="x", operation="cover_letter"))
    assert out.metadata.get("budget_exceeded") and budget.LIMIT_NOTE["en"].strip() in out.content
    assert budget.LIMIT_NOTE["ar"].strip() in out.content
    from apps.intelligence.career_ai import CareerAIService

    with pytest.raises(gateway.AIBudgetExceeded):  # callers catch it and show their no-AI path
        CareerAIService().invoke_model("x", operation="cover_letter")


@pytest.mark.django_db
def test_admin_copilot_at_the_limit_is_a_clear_429_not_a_500(monkeypatch):
    from apps.intelligence import admin_agent

    FeatureFlag.objects.update_or_create(key="admin_agent", defaults={"label": "a", "is_enabled": True})
    cache.clear()
    AIBudget.objects.create(scope="global", monthly_limit_usd=Decimal("1"), hard_stop=True)
    _spend("2")
    monkeypatch.setattr(admin_agent, "_admin_agent", None)
    admin = User.objects.create_user(email="limit-admin@example.test", password=None, role="admin", is_superuser=True)
    c = APIClient()
    c.force_authenticate(admin)
    r = c.post("/api/v1/admin-api/copilot/chat/", {"message": "health?"}, format="json")
    assert r.status_code == 429, r.content
    assert "AI limit reached" in r.content.decode()

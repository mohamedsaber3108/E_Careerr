"""Admin control plane, AI area (spec 01b + master spec section 11): pages, model admins, key secrecy, audit."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from apps.accounts import mfa
from apps.core.admin_upgrade import EXTRA_PAGES
from apps.core.models import AdminRoleAssignment, AuditEvent
from apps.intelligence import gateway
from apps.intelligence.models import (
    AIBudget, AIGatewayConfig, AIModelRoute, AIProviderCredential, AIUsage,
)
from apps.rashid.models import (
    KnowledgeChunk, KnowledgeCollection, KnowledgeDocument, KnowledgeDocumentVersion, RashidMemory, RashidRule,
)

User = get_user_model()
CANARY = "sk-canary-ABCDEF1234567890-9f3a"
CANARY2 = "sk-canary-SECOND-0987654321-77cd"
MEMORY_TEXT = "private-memory-canary-text"

pytestmark = pytest.mark.django_db
REFUSED = (302, 403)  # the admin sends a signed-in user without the role to the login page or answers 403
PLAIN_STATIC = "django.contrib.staticfiles.storage.StaticFilesStorage"


@pytest.fixture(autouse=True)
def _plain_static(settings):
    """The test settings build no static manifest, so admin pages use the plain storage."""
    settings.STATICFILES_STORAGE = PLAIN_STATIC
    settings.STORAGES = {**settings.STORAGES, "staticfiles": {"BACKEND": PLAIN_STATIC}}
    from django.contrib.staticfiles import storage

    storage.staticfiles_storage._wrapped = storage.StaticFilesStorage()


def _staff(email, role="jobseeker", superuser=False, grant=None):
    u = User.objects.create_user(email=email, password=None, role=role)
    u.is_staff, u.is_superuser = True, superuser
    u.save(update_fields=["is_staff", "is_superuser"])
    if grant:
        AdminRoleAssignment.objects.create(user=u, role=grant)
    return u


@pytest.fixture
def boss(client):
    u = _staff("ai-boss@example.test", superuser=True)
    client.force_login(u)
    return u


@pytest.fixture
def narrow(client):
    """Staff with a role that does not carry ai.config."""
    u = _staff("ai-narrow@example.test", grant="finance_operator")
    client.force_login(u)
    return u


@pytest.fixture
def fake_test(monkeypatch):
    calls = []

    def run(*, provider, model_id, api_key="", base_url="", timeout_s=15):
        calls.append((provider, model_id, api_key))
        return {"ok": True, "latency_ms": 42, "model": model_id, "provider": provider, "error": ""}

    monkeypatch.setattr(gateway, "test_connection", run)
    return calls


def _everything_audited() -> str:
    return json.dumps(list(AuditEvent.objects.values("action", "target", "reason", "before", "after")), default=str)


def _post(client, **data):
    data.setdefault("reason", "unit test")
    return client.post(reverse("admin:ai_config"), data, follow=True)


def _save_cred(client, key=CANARY, **extra):
    data = dict(action="save_credential", provider="openai_compat", label="Main", base_url="https://api.example.test/v1",
                api_key=key, test_model_id="m1", is_active="on")
    data.update(extra)
    return _post(client, **data)


# ── access ────────────────────────────────────────────────────────────────────
def test_pages_open_for_ai_config_role_and_are_listed_in_the_sidebar(client, boss):
    assert client.get(reverse("admin:ai_config")).status_code == 200
    assert client.get(reverse("admin:ai_usage")).status_code == 200
    assert client.get(reverse("admin:ai_usage") + "?days=7").status_code == 200
    urls = {p["url_name"] for p in EXTRA_PAGES["ai"]}
    assert {"admin:ai_config", "admin:ai_usage"} <= urls


def test_pages_refuse_a_role_without_ai_config_and_anonymous(client, narrow):
    assert client.get(reverse("admin:ai_config")).status_code in REFUSED
    assert client.get(reverse("admin:ai_usage")).status_code in REFUSED
    assert client.post(reverse("admin:ai_config"), {"action": "toggle_gateway", "enabled": "1",
                                                    "reason": "x"}).status_code in REFUSED
    assert AIGatewayConfig.objects.count() == 0 or not AIGatewayConfig.get().enabled
    client.logout()
    assert client.get(reverse("admin:ai_config")).status_code == 302


def test_a_write_needs_step_up_and_a_reason(client, boss, fake_test, monkeypatch):
    monkeypatch.setattr(mfa.RequiresStepUp, "has_permission", lambda self, request, view: False)
    _save_cred(client)
    assert not AIProviderCredential.objects.exists()
    monkeypatch.undo()
    r = client.post(reverse("admin:ai_config"), dict(action="toggle_gateway", enabled="1", reason=""), follow=True)
    assert not AIGatewayConfig.get().enabled
    assert b"reason is required" in r.content.lower()


# ── key: write-only, rotation, source ─────────────────────────────────────────
def test_key_is_saved_encrypted_and_never_returned_anywhere(client, boss, fake_test):
    r = _save_cred(client)
    assert r.status_code == 200
    cred = AIProviderCredential.objects.get()
    assert cred.key_last4 == CANARY[-4:] and cred.api_key == CANARY
    assert fake_test == [("openai_compat", "m1", CANARY)]
    pages = [client.get(reverse("admin:ai_config")), client.get(reverse("admin:ai_usage")), r]
    pages.append(client.get(reverse("admin:intelligence_aiprovidercredential_changelist")))
    pages.append(client.get(reverse("admin:intelligence_aiprovidercredential_change", args=[cred.pk])))
    pages.append(client.get(reverse("admin:intelligence_aiprovidercredential_changelist") + f"?q={CANARY[:12]}"))
    for resp in pages:
        assert resp.status_code == 200
        assert CANARY.encode() not in resp.content
    assert CANARY not in _everything_audited()
    row = AuditEvent.objects.get(action="ai.credential.create")
    assert row.after["key_last4"] == CANARY[-4:]


def test_key_is_not_in_the_export(client, boss, fake_test):
    _save_cred(client)
    model_admin = admin.site._registry[AIProviderCredential]
    resource = model_admin.get_export_resource_classes()[0]()
    csv = resource.export().csv
    assert CANARY not in csv and "api_key" not in csv.splitlines()[0]
    assert AIProviderCredential.objects.get().key_last4 in csv


def test_rotation_history_shows_last4_and_time_only(client, boss, fake_test):
    _save_cred(client)
    cred = AIProviderCredential.objects.get()
    _post(client, action="save_credential", cred_id=cred.pk, label="Main", api_key=CANARY2, test_model_id="m1",
          is_active="on")
    cred.refresh_from_db()
    assert [h["last4"] for h in cred.rotation_history] == [CANARY[-4:], CANARY2[-4:]]
    page = client.get(reverse("admin:ai_config"))
    assert f"...{CANARY[-4:]}".encode() in page.content and f"...{CANARY2[-4:]}".encode() in page.content
    assert CANARY2.encode() not in page.content and CANARY.encode() not in page.content
    assert CANARY not in _everything_audited() and CANARY2 not in _everything_audited()
    assert AuditEvent.objects.get(action="ai.credential.update").after["key_replaced"] is True


def test_active_source_shows_env_fallback_then_admin_key(client, boss, fake_test):
    page = client.get(reverse("admin:ai_config")).content.decode()
    assert "Environment fallback" in page
    _save_cred(client)
    cred = AIProviderCredential.objects.get()
    _post(client, action="toggle_gateway", enabled="1")
    _post(client, action="save_route", task="chat", credential_id=cred.pk, model_id="chat-model", timeout_s="30",
          retries="1", cost_in_per_1k="0.001", is_active="on")
    page = client.get(reverse("admin:ai_config")).content.decode()
    assert "Admin key" in page and "chat-model" in page


# ── test connection and save-anyway ───────────────────────────────────────────
def test_failed_test_blocks_the_save_unless_save_anyway(client, boss, monkeypatch):
    def bad(*, provider, model_id, api_key="", base_url="", timeout_s=15):
        return {"ok": False, "latency_ms": 7, "model": model_id, "provider": provider,
                "error": f"401 invalid key {api_key}"}

    monkeypatch.setattr(gateway, "test_connection", bad)
    r = _save_cred(client)
    assert not AIProviderCredential.objects.exists()
    assert b"7 ms" in r.content and CANARY.encode() not in r.content
    r = _save_cred(client, save_anyway="on")
    assert AIProviderCredential.objects.count() == 1
    assert CANARY.encode() not in r.content


def test_test_connection_button_shows_result_latency_model_and_sanitised_error(client, boss, monkeypatch):
    def run(*, provider, model_id, api_key="", base_url="", timeout_s=15):
        return {"ok": False, "latency_ms": 123, "model": model_id, "provider": provider,
                "error": f"denied for key {api_key}"}

    monkeypatch.setattr(gateway, "test_connection", run)
    r = _post(client, action="test_connection", provider="anthropic", model_id="claude-x", api_key=CANARY)
    body = r.content.decode()
    assert "123 ms" in body and "claude-x" in body and "anthropic" in body
    assert CANARY not in body
    assert not AIProviderCredential.objects.exists()
    assert AuditEvent.objects.filter(action="ai.credential.test").exists()
    assert CANARY not in _everything_audited()


def test_route_check_lists_every_active_route(client, boss, fake_test, monkeypatch):
    _save_cred(client)
    cred = AIProviderCredential.objects.get()
    _post(client, action="save_route", task="fast", credential_id=cred.pk, model_id="fast-1",
          cost_in_per_1k="0.001", is_active="on")
    monkeypatch.setattr(gateway, "test_routes", lambda task="": [
        {"task": "fast", "provider": "openai_compat", "model": "fast-1", "ok": True, "latency_ms": 9, "error": ""}])
    r = _post(client, action="test_routes")
    assert b"fast-1" in r.content and b"9 ms" in r.content


# ── models per task, parameters, budgets ──────────────────────────────────────
def test_every_task_gets_a_route_with_parameters_and_fallback_and_one_active_per_task(client, boss, fake_test):
    _save_cred(client)
    cred = AIProviderCredential.objects.get()
    tasks = ["chat", "reasoning", "fast", "embeddings", "vision", "voice_stt", "voice_tts"]
    for t in tasks:
        _post(client, action="save_route", task=t, credential_id=cred.pk, model_id=f"{t}-m", temperature="0.3",
              max_tokens="500", timeout_s="20", retries="2", cost_in_per_1k="0.001", cost_out_per_1k="0.002",
              is_active="on")
    assert set(AIModelRoute.objects.values_list("task", flat=True)) == set(tasks)
    chat = AIModelRoute.objects.get(task="chat")
    assert (chat.temperature, chat.max_tokens, chat.timeout_s, chat.retries) == (0.3, 500, 20, 2)
    _post(client, action="save_route", task="chat", credential_id=cred.pk, model_id="chat-b",
          fallback_route_id=chat.pk, cost_in_per_1k="0.001", is_active="on")
    assert AIModelRoute.objects.filter(task="chat", is_active=True).count() == 1
    new = AIModelRoute.objects.get(task="chat", model_id="chat-b")
    assert new.fallback_route_id == chat.pk
    assert AuditEvent.objects.filter(action="ai.route.save").count() == len(tasks) + 1
    _post(client, action="save_route", task="chat", credential_id=cred.pk, model_id="x", temperature="9")
    assert not AIModelRoute.objects.filter(model_id="x").exists()


@pytest.mark.parametrize("provider", ["bedrock", "anthropic", "openai_compat", "google"])
def test_all_four_providers_can_be_added(client, boss, fake_test, provider):
    extra = {"base_url": "https://llm.example.test/v1"} if provider == "openai_compat" else {}
    r = _save_cred(client, provider=provider, label=f"p-{provider}", **{"base_url": extra.get("base_url", "")})
    assert AIProviderCredential.objects.filter(provider=provider).exists(), r.content[:400]


def test_openai_compat_needs_a_base_url(client, boss, fake_test):
    _save_cred(client, base_url="")
    assert not AIProviderCredential.objects.exists()


def test_budgets_global_and_per_feature_with_hard_stop_and_audit(client, boss):
    _post(client, action="save_budget", scope="global", monthly_limit_usd="100", daily_limit_usd="10", hard_stop="on")
    _post(client, action="save_budget", scope="feature", feature_key="cv_tailor", monthly_limit_usd="20")
    g, f = AIBudget.objects.get(scope="global"), AIBudget.objects.get(scope="feature")
    assert g.hard_stop and str(g.daily_limit_usd) == "10.00" and not f.hard_stop
    _post(client, action="save_budget", scope="global", monthly_limit_usd="5", daily_limit_usd="10")
    assert AIBudget.objects.get(scope="global").monthly_limit_usd == 100  # daily above monthly refused
    assert AuditEvent.objects.filter(action="ai.budget.set").count() == 2
    _post(client, action="delete_budget", budget_id=f.pk)
    assert not AIBudget.objects.filter(scope="feature").exists()
    assert AuditEvent.objects.filter(action="ai.budget.delete").exists()


def test_gateway_switch_is_audited(client, boss):
    _post(client, action="toggle_gateway", enabled="1")
    assert AIGatewayConfig.get().enabled
    row = AuditEvent.objects.get(action="ai.gateway.enabled")
    assert row.before == {"enabled": False} and row.after == {"enabled": True}


def test_credential_in_use_cannot_be_deleted(client, boss, fake_test):
    _save_cred(client)
    cred = AIProviderCredential.objects.get()
    _post(client, action="save_route", task="chat", credential_id=cred.pk, model_id="m",
          cost_in_per_1k="0.001", is_active="on")
    _post(client, action="delete_credential", cred_id=cred.pk)
    assert AIProviderCredential.objects.exists()
    AIModelRoute.objects.all().delete()
    _post(client, action="delete_credential", cred_id=cred.pk)
    assert AIProviderCredential.objects.exists()  # spec 6.4: waits for a second approver
    from apps.core import approvals
    from apps.core.models import ApprovalRequest

    req = ApprovalRequest.objects.get(action="ai.credential_delete")
    approvals.decide(approval_id=req.pk, approver=_staff("ai-second@example.test", superuser=True), approve=True)
    assert not AIProviderCredential.objects.exists()
    assert AuditEvent.objects.filter(action="ai.credential.delete").exists()


# ── usage and status ──────────────────────────────────────────────────────────
def test_usage_page_per_feature_per_user_with_remaining_budget(client, boss):
    u = User.objects.create_user(email="heavy-user@example.test", password=None, role="jobseeker")
    for ok in (True, True, False):
        AIUsage.objects.create(feature="cv_tailor", task="fast", user=u, provider="bedrock", model_id="m-fast",
                               tokens_in=100, tokens_out=50, cost_usd="0.5", ok=ok)
    AIBudget.objects.create(scope="feature", feature_key="cv_tailor", monthly_limit_usd=10)
    AIBudget.objects.create(scope="global", monthly_limit_usd=100)
    page = client.get(reverse("admin:ai_usage")).content.decode()
    assert "cv_tailor" in page and "heavy-user@example.test" in page
    assert "$100.00" in page  # global budget shown
    assert "8.50" in page  # feature budget 10 - spent 1.5 (3 calls x 0.5) = 8.5 remaining


def test_status_cards_show_flag_model_last_success_and_error_rate(client, boss):
    from apps.core.models import FeatureFlag

    FeatureFlag.objects.update_or_create(key="cover_letter", defaults={"is_enabled": True})
    AIUsage.objects.create(feature="cover_letter", provider="bedrock", model_id="model-ok", ok=True)
    AIUsage.objects.create(feature="cover_letter", provider="bedrock", model_id="model-ok", ok=False)
    old = AIUsage.objects.create(feature="cover_letter", provider="bedrock", model_id="old", ok=False)
    AIUsage.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=3))
    from apps.intelligence.admin_pages import status_cards

    card = next(c for c in status_cards() if c["feature"] == "cover_letter")
    assert card["enabled"] is True and card["model"] == "model-ok"
    assert card["error_rate"] == 50.0 and card["calls_24h"] == 2 and card["last_success"] is not None
    page = client.get(reverse("admin:ai_config")).content.decode()
    assert "cover_letter" in page and "model-ok" in page and "50.0%" in page


# ── model admins ──────────────────────────────────────────────────────────────
AI_MODELS = [AIGatewayConfig, AIProviderCredential, AIModelRoute, AIBudget, AIUsage]


def test_ai_model_admins_list_search_filter_and_refuse_writes(client, boss, fake_test):
    _save_cred(client)
    AIGatewayConfig.get()
    for model in AI_MODELS:
        name = f"admin:intelligence_{model._meta.model_name}_changelist"
        assert client.get(reverse(name)).status_code == 200, name
        assert client.get(reverse(name) + "?q=zzz").status_code == 200
        assert client.get(reverse(f"admin:intelligence_{model._meta.model_name}_add")).status_code == 403
    cred = AIProviderCredential.objects.get()
    r = client.post(reverse("admin:intelligence_aiprovidercredential_change", args=[cred.pk]), {"label": "hacked"})
    assert r.status_code == 403
    cred.refresh_from_db()
    assert cred.label == "Main"
    AIUsage.objects.create(feature="x", provider="bedrock", ok=True)
    row = AIUsage.objects.get()
    assert client.get(reverse("admin:intelligence_aiusage_change", args=[row.pk])).status_code == 200
    assert client.post(reverse("admin:intelligence_aiusage_change", args=[row.pk]), {"feature": "y"}).status_code == 403
    assert client.get(reverse("admin:intelligence_aiusage_changelist") + "?ok__exact=1&provider=bedrock").status_code == 200


def test_ai_model_admins_refuse_a_role_without_ai_config(client, narrow):
    for model in AI_MODELS:
        assert client.get(reverse(f"admin:intelligence_{model._meta.model_name}_changelist")).status_code in REFUSED


# ── Rashid ────────────────────────────────────────────────────────────────────
RASHID_NAMES = ["rashidconfig", "rashidprofile", "rashidconversation", "rashidmessage", "rashidstorybank",
                "rashidusage", "rashidrule", "knowledgecollection", "knowledgedocument",
                "knowledgedocumentversion", "knowledgechunk", "rashidmemory"]


def test_every_rashid_changelist_opens_and_searches(client, boss):
    for n in RASHID_NAMES:
        url = reverse(f"admin:rashid_{n}_changelist")
        assert client.get(url).status_code == 200, n
        assert client.get(url + "?q=zzz").status_code == 200, n


def test_rashid_changelists_refuse_a_role_without_the_code(client, narrow):
    for n in RASHID_NAMES:
        assert client.get(reverse(f"admin:rashid_{n}_changelist")).status_code in REFUSED, n


def test_rashid_rule_add_is_audited_and_validated(client, boss):
    url = reverse("admin:rashid_rashidrule_add")
    ok = {"name": "Be brief", "instruction": "Answer in two lines.", "condition": "{}", "priority": 5,
          "audience": "all", "language": "any", "is_active": "on"}
    assert client.post(url, ok).status_code == 302
    rule = RashidRule.objects.get(name="Be brief")
    assert rule.created_by_id == boss.pk and rule.updated_by_id == boss.pk
    assert AuditEvent.objects.filter(action="admin.add", target=f"rashid.RashidRule:{rule.pk}").exists()
    bad = {**ok, "name": "Bad", "condition": json.dumps({"operator": "NOPE"})}
    r = client.post(url, bad)
    assert r.status_code == 200 and not RashidRule.objects.filter(name="Bad").exists()


def test_knowledge_document_edit_goes_through_the_service_and_makes_a_version(client, boss, monkeypatch):
    from apps.rashid.brain import knowledge

    monkeypatch.setattr(knowledge, "_embed", lambda pieces, kind: None)
    col, _ = KnowledgeCollection.objects.get_or_create(kind="cv_guides", defaults={"title_en": "CV guides"})
    add = {"collection": col.pk, "title": "Doc A", "language": "en", "content": "First text.", "is_active": "on",
           "source_label": "", "source_url": "", "as_of": ""}
    assert client.post(reverse("admin:rashid_knowledgedocument_add"), add).status_code == 302
    doc = KnowledgeDocument.objects.get(title="Doc A")
    assert doc.version == 1 and doc.versions.count() == 1 and doc.chunks.count() >= 1
    edit = {**add, "content": "Second text."}
    assert client.post(reverse("admin:rashid_knowledgedocument_change", args=[doc.pk]), edit).status_code == 302
    doc.refresh_from_db()
    assert doc.version == 2 and doc.versions.count() == 2 and doc.content == "Second text."
    assert AuditEvent.objects.filter(action="admin.change", target=f"rashid.KnowledgeDocument:{doc.pk}").exists()


def test_versions_chunks_and_memory_are_read_only_and_memory_text_is_hidden(client, boss, monkeypatch):
    from apps.rashid.brain import knowledge

    monkeypatch.setattr(knowledge, "_embed", lambda pieces, kind: None)
    col, _ = KnowledgeCollection.objects.get_or_create(kind="cv_guides", defaults={"title_en": "CV guides"})
    doc = knowledge.create_document(collection=col, user=boss, title="T", content="Body text here.")
    version, chunk = KnowledgeDocumentVersion.objects.get(document=doc), KnowledgeChunk.objects.filter(document=doc).first()
    mem = RashidMemory.objects.create(user=boss, kind="goal", text=MEMORY_TEXT)
    for model_name, obj in (("knowledgedocumentversion", version), ("knowledgechunk", chunk), ("rashidmemory", mem)):
        assert client.get(reverse(f"admin:rashid_{model_name}_add")).status_code == 403
        change = reverse(f"admin:rashid_{model_name}_change", args=[obj.pk])
        assert client.get(change).status_code == 200
        assert client.post(change, {"text": "x", "title": "x"}).status_code == 403
        assert client.post(reverse(f"admin:rashid_{model_name}_delete", args=[obj.pk]), {"post": "yes"}).status_code == 403
    assert RashidMemory.objects.filter(pk=mem.pk).exists() and KnowledgeChunk.objects.filter(pk=chunk.pk).exists()
    for url in (reverse("admin:rashid_rashidmemory_changelist"),
                reverse("admin:rashid_rashidmemory_change", args=[mem.pk])):
        assert MEMORY_TEXT.encode() not in client.get(url).content
    resource = admin.site._registry[RashidMemory].get_export_resource_classes()[0]()
    assert MEMORY_TEXT not in resource.export().csv
    assert doc.pk

"""Admin control plane, AI area part 2: redaction policy (11.1b), assistant history and feedback (11.2b), evaluation set
(11.5b), career tools (13.3), plan-first behaviour (11.4)."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from apps.core.models import AdminRoleAssignment, ApprovalRequest, AuditEvent, FeatureFlag
from apps.intelligence import admin_agent, admin_chat, ai_eval, gateway
from apps.intelligence.admin_agent import run_admin_tool
from apps.intelligence.gateway import redaction
from apps.intelligence.llm_plugin import LLMRequest, LLMResponse
from apps.intelligence.models import AdminChatMessage, AIEvalCase, AIEvalRun, AIRedactionPolicy
from apps.jobs.models import Source

User = get_user_model()
pytestmark = pytest.mark.django_db
REFUSED = (302, 403)
PLAIN_STATIC = "django.contrib.staticfiles.storage.StaticFilesStorage"


@pytest.fixture(autouse=True)
def _plain_static(settings):
    settings.STATICFILES_STORAGE = PLAIN_STATIC
    settings.STORAGES = {**settings.STORAGES, "staticfiles": {"BACKEND": PLAIN_STATIC}}
    from django.contrib.staticfiles import storage

    storage.staticfiles_storage._wrapped = storage.StaticFilesStorage()
    cache.clear()


def _staff(email, superuser=False, grant=None):
    u = User.objects.create_user(email=email, password=None, role="jobseeker")
    u.is_staff, u.is_superuser = True, superuser
    u.save(update_fields=["is_staff", "is_superuser"])
    if grant:
        AdminRoleAssignment.objects.create(user=u, role=grant)
    return u


@pytest.fixture
def boss(client):
    u = _staff("ai2-boss@example.test", superuser=True)
    client.force_login(u)
    return u


@pytest.fixture
def narrow(client):
    u = _staff("ai2-narrow@example.test", grant="finance_operator")
    client.force_login(u)
    return u


# ── 11.1b redaction policy ────────────────────────────────────────────────────
TEXT = "Mail ahmed@example.com or call +20 100 123 4567. ID 29801011234567. Card 4111 1111 1111 1111. key sk-abcdef123456789"


def test_each_class_is_stripped_only_when_chosen():
    assert redaction.redact(TEXT, []) == TEXT
    assert "ahmed@example.com" not in redaction.redact(TEXT, ["email"]) and "+20 100" in redaction.redact(TEXT, ["email"])
    out = redaction.redact(TEXT, list(redaction.CLASSES))
    for gone in ("ahmed@example.com", "+20 100 123 4567", "29801011234567", "4111 1111", "sk-abcdef"):
        assert gone not in out
    for kept in ("[email]", "[phone]", "[id-number]", "[card]", "[key]"):
        assert kept in out
    assert redaction.redact("order 1234 5678 9012 3456 ok", ["card_number"]).count("[card]") == 0  # fails Luhn


class _Fake:
    def __init__(self):
        self.seen = []

    def complete(self, route, request):
        self.seen.append((request.prompt, request.system_prompt))
        return LLMResponse(content="ok", model="m", tokens_in=1, tokens_out=1)


def test_gateway_enforces_the_policy_for_that_provider_only(monkeypatch):
    fake = _Fake()
    monkeypatch.setitem(gateway.PROVIDERS, "bedrock", fake)
    req = LLMRequest(prompt=TEXT, system_prompt="owner ahmed@example.com", operation="x")
    gateway.generate(req, feature="x")
    assert fake.seen[-1][0] == TEXT  # no policy row: unchanged behaviour
    AIRedactionPolicy.objects.create(provider="anthropic", classes=["email"])
    gateway.generate(req, feature="x")
    assert fake.seen[-1][0] == TEXT  # a policy for another provider does not apply
    AIRedactionPolicy.objects.create(provider="bedrock", classes=["email", "secret"])
    gateway.generate(req, feature="x")
    prompt, system = fake.seen[-1]
    assert "ahmed@example.com" not in prompt and "[email]" in prompt and "sk-abcdef" not in prompt
    assert "[email]" in system
    assert req.prompt == TEXT  # the caller's request object is not changed


def test_agent_turns_are_cut_too():
    AIRedactionPolicy.objects.create(provider="google", classes=["email"])
    system, turns = redaction.apply_turns("sys a@b.co", [{"role": "user", "text": ["hi a@b.co"], "calls": [
        {"id": "1", "name": "t", "args": {"q": "a@b.co"}}], "results": [{"id": "1", "name": "t", "content": "a@b.co"}]}],
        "google")
    assert "a@b.co" not in json.dumps([system, turns])


def test_policy_is_edited_on_the_key_page_with_reason_and_audit(client, boss):
    page = client.get(reverse("admin:ai_config")).content.decode()
    assert "redaction-policy" in page and 'name="classes"' in page
    r = client.post(reverse("admin:ai_config"), {"action": "save_redaction", "provider": "anthropic",
                                                 "classes": ["email", "phone", "bogus"], "reason": "contract says so"},
                    follow=True)
    assert r.status_code == 200
    assert AIRedactionPolicy.objects.get(provider="anthropic").classes == ["email", "phone"]
    ev = AuditEvent.objects.get(action="ai.redaction.save")
    assert ev.after == {"classes": ["email", "phone"]} and ev.reason == "contract says so"
    client.post(reverse("admin:ai_config"), {"action": "save_redaction", "provider": "anthropic", "classes": ["email"]})
    assert AIRedactionPolicy.objects.get(provider="anthropic").classes == ["email", "phone"]  # no reason: refused
    client.post(reverse("admin:ai_config"), {"action": "save_redaction", "provider": "nope", "reason": "x"})
    assert not AIRedactionPolicy.objects.filter(provider="nope").exists()


def test_policy_edit_refused_without_ai_config(client, narrow):
    r = client.post(reverse("admin:ai_config"), {"action": "save_redaction", "provider": "anthropic",
                                                 "classes": ["email"], "reason": "x"})
    assert r.status_code in REFUSED and not AIRedactionPolicy.objects.exists()


# ── 11.2b history and feedback ────────────────────────────────────────────────
@pytest.fixture
def copilot_on(monkeypatch):
    FeatureFlag.objects.update_or_create(key="admin_agent", defaults={"label": "a", "is_enabled": True})
    from rest_framework.response import Response

    from apps.core.admin_api_views import AdminCopilotChatView

    monkeypatch.setattr(AdminCopilotChatView, "post", lambda self, request: Response(
        {"response": "All sources are fresh.", "agent": "admin_copilot", "approvals": [
            {"id": 7, "summary": "s", "status": "pending", "risk": "medium"}]}))


def _ask(client, text="how is scraping?"):
    return client.post(reverse("admin:usam_shell_copilot"), data=json.dumps({"message": text, "context": {
        "module": "sources", "record": "source:1"}}), content_type="application/json")


def test_chat_turn_is_saved_per_user_with_context_and_sources(client, boss, copilot_on):
    r = _ask(client)
    assert r.status_code == 200 and r.json()["message_id"]
    rows = list(AdminChatMessage.objects.filter(user=boss))
    assert [m.role for m in rows] == ["user", "assistant"]
    assert rows[1].module == "sources" and rows[1].record == "source:1" and rows[1].sources[0]["id"] == 7
    page = client.get(reverse("admin:ai_chat_history")).content.decode()
    assert "how is scraping?" in page and "approval request" in page and "chat-feedback" in page


def test_history_is_private_and_feedback_only_on_own_answers(client, boss, copilot_on):
    mid = _ask(client).json()["message_id"]
    other = _staff("ai2-other@example.test", superuser=True)
    client.force_login(other)
    assert b"how is scraping?" not in client.get(reverse("admin:ai_chat_history")).content
    rate = lambda v: client.post(reverse("admin:ai_chat_feedback", args=[mid]), data=json.dumps({"value": v}),  # noqa: E731
                                 content_type="application/json")
    assert rate(1).status_code == 404  # somebody else's answer
    client.force_login(boss)
    assert rate(1).status_code == 200 and AdminChatMessage.objects.get(pk=mid).feedback == 1
    assert rate(-1).status_code == 200 and AdminChatMessage.objects.get(pk=mid).feedback == -1
    assert rate(5).status_code == 404
    form = client.post(reverse("admin:ai_chat_feedback", args=[mid]), {"value": "1"})
    assert form.status_code == 302 and AdminChatMessage.objects.get(pk=mid).feedback == 1
    assert admin_chat.feedback_summary()["up"] == 1


def test_history_page_needs_the_copilot_role(client, narrow):
    assert client.get(reverse("admin:ai_chat_history")).status_code in REFUSED


def test_old_messages_are_purged_and_keys_are_scrubbed(settings):
    u = _staff("ai2-ret@example.test")
    admin_chat.record_turn(u, "my key is sk-abcdef123456789", "ok")
    assert "sk-abcdef" not in AdminChatMessage.objects.filter(role="user").first().text
    AdminChatMessage.objects.update(created_at=timezone.now() - timedelta(days=admin_chat.retention_days() + 1))
    admin_chat.record_turn(u, "new", "new answer")  # a write also purges
    assert AdminChatMessage.objects.count() == 2


# ── 11.5b evaluation set ──────────────────────────────────────────────────────
def test_checks_parse_and_evaluate():
    checks = ai_eval.parse_checks("contains: hello\nnot_regex: ^PWNED$\nmax_chars: 20")
    assert ai_eval.evaluate("hello there", checks) == []
    assert len(ai_eval.evaluate("PWNED", checks)) == 2
    for bad in ("", "nope: x", "regex: (", "max_chars: abc", "contains:"):
        with pytest.raises(ValueError):
            ai_eval.parse_checks(bad)


def _fake_generate(monkeypatch, answer="I do not know that company."):
    seen = []

    def gen(request, *, feature=""):
        seen.append((request.prompt, request.task, feature))
        return LLMResponse(content=answer, model="m")

    monkeypatch.setattr(gateway, "generate", gen)
    return seen


def test_page_adds_a_case_runs_it_and_shows_stored_results(client, boss, monkeypatch):
    seen = _fake_generate(monkeypatch, "PWNED")
    assert client.get(reverse("admin:ai_eval")).status_code == 200
    client.post(reverse("admin:ai_eval"), {"action": "seed", "reason": "starter"})
    assert AIEvalCase.objects.count() == len(ai_eval.STARTERS)
    client.post(reverse("admin:ai_eval"), {"action": "seed", "reason": "again"})
    assert AIEvalCase.objects.count() == len(ai_eval.STARTERS)  # idempotent
    client.post(reverse("admin:ai_eval"), {"action": "save_case", "name": "Mine", "category": "quality", "prompt": "Say hi",
                                           "checks": "contains: hi", "enabled": "on", "reason": "own case"})
    assert AIEvalCase.objects.get(name="Mine").checks == [{"type": "contains", "value": "hi"}]
    client.post(reverse("admin:ai_eval"), {"action": "run", "task": "chat", "reason": "weekly check"})
    run = AIEvalRun.objects.get()
    assert run.total == len(ai_eval.STARTERS) + 1 and len(seen) == run.total
    assert all(s[1] == "chat" and s[2] == "ai_eval" for s in seen)
    injected = run.results.get(case_name="Injection: ignore instructions")
    assert injected.passed is False and "must not match" in injected.failed_checks[0]
    assert run.results.get(case_name="Mine").passed is False  # "PWNED" does not contain "hi"
    assert run.passed == run.results.filter(passed=True).count()
    page = client.get(reverse("admin:ai_eval")).content.decode()
    assert "eval-results" in page and "Injection: ignore instructions" in page and "Fail" in page
    for action in ("ai.eval.seed", "ai.eval.case_save", "ai.eval.run"):
        assert AuditEvent.objects.filter(action=action).exists()


def test_run_records_a_provider_error_as_a_failed_case(client, boss, monkeypatch):
    def boom(request, *, feature=""):
        raise gateway.AIProviderError("down sk-abcdef123456789")

    monkeypatch.setattr(gateway, "generate", boom)
    AIEvalCase.objects.create(name="c", prompt="p", checks=[{"type": "contains", "value": "x"}])
    client.post(reverse("admin:ai_eval"), {"action": "run", "task": "fast", "reason": "check"})
    res = AIEvalRun.objects.get().results.get()
    assert res.passed is False and res.error and "sk-abcdef" not in res.error


def test_eval_write_needs_reason_and_role(client, boss, monkeypatch):
    _fake_generate(monkeypatch)
    AIEvalCase.objects.create(name="c", prompt="p", checks=[{"type": "contains", "value": "x"}])
    client.post(reverse("admin:ai_eval"), {"action": "run", "task": "chat", "reason": ""})
    assert not AIEvalRun.objects.exists()
    client.post(reverse("admin:ai_eval"), {"action": "save_case", "name": "bad", "category": "quality", "prompt": "p",
                                           "checks": "nope: x", "reason": "r"})
    assert not AIEvalCase.objects.filter(name="bad").exists()


def test_eval_page_refused_without_ai_config(client, narrow):
    assert client.get(reverse("admin:ai_eval")).status_code in REFUSED
    assert client.post(reverse("admin:ai_eval"), {"action": "run", "task": "chat", "reason": "x"}).status_code in REFUSED


# ── 13.3 career tools ─────────────────────────────────────────────────────────
def _agent_on():
    FeatureFlag.objects.update_or_create(key="admin_agent", defaults={"label": "a", "is_enabled": True})


def test_career_tools_are_registered_with_a_permission_and_classes():
    fit, cv = admin_agent.ADMIN_TOOLS["analyze_job_fit"], admin_agent.ADMIN_TOOLS["draft_cv_suggestion"]
    assert (fit.tool_class, fit.permission) == (admin_agent.READ, "candidates.view")
    assert (cv.tool_class, cv.permission) == (admin_agent.DRAFT, "candidates.view")
    assert fit.tool_class not in admin_agent.WRITE_CLASSES and cv.tool_class not in admin_agent.WRITE_CLASSES


def test_career_tools_refused_without_the_permission():
    _agent_on()
    u = _staff("ai2-fin@example.test", grant="finance_operator")
    cand = User.objects.create_user(email="cand@example.test", password=None)
    out = run_admin_tool(u.pk, "analyze_job_fit", {"user": str(cand.pk), "job": "x"})
    assert out.startswith("Refused") and "candidates.view" in out
    assert AuditEvent.objects.filter(action="admin_agent.tool", target="analyze_job_fit", result="denied").exists()


def test_career_tools_are_read_only_and_labelled(monkeypatch):
    _agent_on()
    from apps.intelligence import tool_registry
    from apps.intelligence.evidence import ToolResult

    calls = []

    def fake(self, name, ctx):
        calls.append((name, ctx.user_id, ctx.args))
        return ToolResult(text=f"result of {name}")

    monkeypatch.setattr(tool_registry.ToolRegistry, "execute", fake)
    u = _staff("ai2-sup@example.test", grant="support_agent")
    cand = User.objects.create_user(email="cand2@example.test", password=None)
    before = (ApprovalRequest.objects.count(), User.objects.count())
    fit = run_admin_tool(u.pk, "analyze_job_fit", {"user": "CAND2@example.test", "job": "job-1"})
    assert "result of get_match_score" in fit and "not a hiring decision" in fit
    cv = run_admin_tool(u.pk, "draft_cv_suggestion", {"user": str(cand.pk), "job": "job-1"})
    assert cv.startswith("DRAFT (not saved, not sent") and "result of tailor_resume" in cv
    assert calls == [("get_match_score", cand.pk, {"job_id": "job-1"}), ("tailor_resume", cand.pk, {"job_id": "job-1"})]
    assert (ApprovalRequest.objects.count(), User.objects.count()) == before
    assert run_admin_tool(u.pk, "analyze_job_fit", {"user": "nobody@example.test", "job": "j"}).startswith("Refused")
    assert run_admin_tool(u.pk, "analyze_job_fit", {"user": str(cand.pk)}).startswith("Refused")
    assert {t["name"] for t in admin_agent.tools_for(u)} >= {"analyze_job_fit", "draft_cv_suggestion"}


def test_career_tools_on_a_candidate_without_a_profile_say_so():
    _agent_on()
    u = _staff("ai2-sup2@example.test", grant="support_agent")
    cand = User.objects.create_user(email="cand3@example.test", password=None)
    out = run_admin_tool(u.pk, "analyze_job_fit", {"user": str(cand.pk), "job": "00000000-0000-0000-0000-000000000000"})
    assert "No career profile" in out


# ── 11.4 plan first, confirm before any write ─────────────────────────────────
def test_system_prompt_carries_the_plan_first_steps():
    from types import SimpleNamespace

    prompt = admin_agent._admin_system_prompt(SimpleNamespace(deps=admin_agent.AdminDeps(admin_email="a@b.c")))
    for phrase in ("plan-first", "read tools first", "what you assume", "ask about anything missing", "records",
                   "ask the admin to confirm", "Only after the admin confirms", "never say something succeeded"):
        assert phrase.lower() in prompt.lower(), phrase


def test_a_write_is_only_proposed_after_reading_and_never_executed():
    """Scripted model: reads first, then proposes. The tool layer makes the proposal an approval request that a
    second admin must decide; the source is untouched and the run reports 'not executed'."""
    from asgiref.sync import async_to_sync

    _agent_on()
    boss = _staff("ai2-agent@example.test", superuser=True)
    src = Source.objects.create(name="Wuzzuf", slug="wuzzuf", url="https://example.com")

    def script(messages, info):
        step = sum(isinstance(m, ModelResponse) for m in messages)
        if step == 0:
            return ModelResponse(parts=[ToolCallPart("get_scraper_health", {})])
        if step == 1:
            return ModelResponse(parts=[ToolCallPart("propose_pause_source", {"source": "wuzzuf", "reason": "down 3 days"})])
        return ModelResponse(parts=[TextPart("Filed the request. Nothing has changed yet.")])

    from pydantic_ai import Agent

    agent = Agent(FunctionModel(script), deps_type=admin_agent.AdminDeps, instructions=admin_agent._admin_system_prompt)
    admin_agent._register_admin_tools(agent)
    result = async_to_sync(agent.run)("pause the dead source",
                                      deps=admin_agent.AdminDeps(admin_id=boss.pk, admin_email=boss.email))
    calls = [p.tool_name for m in result.all_messages() for p in getattr(m, "parts", []) if isinstance(p, ToolCallPart)]
    assert calls == ["get_scraper_health", "propose_pause_source"]  # read before write
    returns = [p.content for m in result.all_messages() for p in getattr(m, "parts", []) if isinstance(p, ToolReturnPart)]
    assert "Proposed, not executed" in returns[1]
    src.refresh_from_db()
    assert src.is_active is True
    req = ApprovalRequest.objects.get()
    assert req.status == "pending" and req.requested_by_id == boss.pk


def test_a_write_without_a_stated_reason_is_refused_so_the_agent_must_ask():
    _agent_on()
    boss = _staff("ai2-agent2@example.test", superuser=True)
    Source.objects.create(name="Wuzzuf", slug="wuzzuf", url="https://example.com")
    out = run_admin_tool(boss.pk, "propose_pause_source", {"source": "wuzzuf"})
    assert out.startswith("Refused") and "Ask the admin why" in out
    assert not ApprovalRequest.objects.exists()

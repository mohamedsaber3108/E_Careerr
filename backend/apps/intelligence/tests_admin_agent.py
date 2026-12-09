"""Spec 05 task 7: admin AI agent. Writes are proposals; permissions, kill switch and audit are server side."""

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from pydantic_ai.models.test import TestModel
from rest_framework.test import APIClient

from apps.core import approvals
from apps.core.models import AdminNotification, ApprovalRequest, AuditEvent, FeatureFlag
from apps.intelligence import admin_agent
from apps.intelligence.admin_agent import run_admin_tool
from apps.jobs.models import Source

User = get_user_model()


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _super(email):
    return User.objects.create_user(email=email, password=None, role="admin", is_superuser=True)


def _plain(email):
    return User.objects.create_user(email=email, password=None)


def _source(name="Wuzzuf"):
    return Source.objects.create(name=name, slug=name.lower(), url="https://example.com")


@pytest.mark.django_db
def test_every_write_tool_is_a_registered_approval_action():
    writes = [t for t in admin_agent.ADMIN_TOOLS.values() if t.tool_class in admin_agent.WRITE_CLASSES]
    assert writes
    for t in writes:
        assert admin_agent.APPROVAL_PREFIX + t.name in approvals.ACTIONS


@pytest.mark.django_db
def test_write_tool_only_proposes_and_is_audited():
    admin = _super("a@x.com")
    src = _source()
    out = run_admin_tool(admin.pk, "propose_pause_source", {"source": "wuzzuf", "reason": "dead"})
    src.refresh_from_db()
    assert src.is_active is True, "the agent must not execute the change"
    req = ApprovalRequest.objects.get()
    assert req.status == "pending" and req.action == "admin_agent.propose_pause_source"
    assert req.requested_by_id == admin.pk and f"#{req.pk}" in out
    assert AuditEvent.objects.filter(action="admin_agent.tool", target="propose_pause_source", result="allowed").exists()


@pytest.mark.django_db
def test_second_admin_approval_runs_the_change_and_verifies_from_db():
    a, b = _super("a@x.com"), _super("b@x.com")
    src = _source()
    run_admin_tool(a.pk, "propose_pause_source", {"source": str(src.pk), "reason": "source is down"})
    req = ApprovalRequest.objects.get()
    with pytest.raises(approvals.ApprovalError) as e:
        approvals.decide(approval_id=req.pk, approver=a, approve=True, note="checked")
    assert e.value.code == "self_approval_blocked"
    done = approvals.decide(approval_id=req.pk, approver=b, approve=True, note="checked")
    src.refresh_from_db()
    assert done.status == "executed" and src.is_active is False
    assert done.result["verified_from_db"] is True


@pytest.mark.django_db
def test_flag_change_is_proposed_and_own_switch_is_protected():
    admin = _super("a@x.com")
    FeatureFlag.objects.update_or_create(key="demo_flag", defaults={"label": "d", "is_enabled": True})
    out = run_admin_tool(admin.pk, "propose_set_feature_flag", {"key": "demo_flag", "enabled": False, "reason": "demo off"})
    assert "Proposed, not executed" in out
    assert FeatureFlag.objects.get(key="demo_flag").is_enabled is True
    own = run_admin_tool(admin.pk, "propose_set_feature_flag", {"key": "admin_agent", "enabled": False, "reason": "try"})
    assert own.startswith("Refused")
    assert ApprovalRequest.objects.count() == 1


@pytest.mark.django_db
def test_missing_permission_is_refused_and_audited_without_a_request():
    user = _plain("p@x.com")
    _source()
    out = run_admin_tool(user.pk, "propose_pause_source", {"source": "wuzzuf"})
    assert out.startswith("Refused")
    assert ApprovalRequest.objects.count() == 0
    assert AuditEvent.objects.filter(action="admin_agent.tool", result="denied", reason__startswith="missing:").exists()
    assert run_admin_tool(user.pk, "get_scraper_health").startswith("Refused")


@pytest.mark.django_db
def test_kill_switch_stops_every_tool():
    admin = _super("a@x.com")
    _source()
    FeatureFlag.objects.update_or_create(key="admin_agent", defaults={"label": "a", "is_enabled": False})
    for name, args in [("get_scraper_health", {}), ("propose_pause_source", {"source": "wuzzuf"})]:
        assert "switched off" in run_admin_tool(admin.pk, name, args)
    assert ApprovalRequest.objects.count() == 0


@pytest.mark.django_db
def test_read_tool_returns_data_and_unknown_source_is_refused():
    admin = _super("a@x.com")
    _source()
    assert "Sources" in run_admin_tool(admin.pk, "get_scraper_health")
    assert run_admin_tool(admin.pk, "propose_pause_source", {"source": "nope"}).startswith("Refused")
    assert "DRAFT" in run_admin_tool(admin.pk, "draft_ops_summary")
    assert ApprovalRequest.objects.count() == 0


@pytest.mark.django_db
def test_agent_tools_run_with_real_orm_inside_the_event_loop(monkeypatch):
    # async_to_sync keeps thread-sensitive ORM calls on this test's thread, so no
    # worker-thread connection leaks into later async tests (websocket consumers).
    from asgiref.sync import async_to_sync

    admin = _super("a@x.com")
    _source("a")  # TestModel passes the string "a" for every text argument
    # The reads that return outside text are left out here (SEC-28 refuses writes beside them, see the next test),
    # so this test still proves the original rule on its own.
    no_text_reads = [t for t in admin_agent.ADMIN_TOOLS if t not in admin_agent.UNTRUSTED_TEXT_READS]
    monkeypatch.setattr("apps.intelligence.agent.get_bedrock_model",
                        lambda *_a, **_k: TestModel(call_tools=no_text_reads))
    agent = admin_agent.create_admin_agent()
    async_to_sync(agent.run)("go", deps=admin_agent.AdminDeps(admin_id=admin.pk, admin_email=admin.email))
    # TestModel calls every tool, including the propose_* ones, without the optional reason: every write was
    # refused (a change needs a reason), the read tools ran on the real ORM, and nothing changed.
    assert not ApprovalRequest.objects.exists()
    assert AuditEvent.objects.filter(action="admin_agent.tool", result="denied", reason__contains="needs a reason").exists()
    assert AuditEvent.objects.filter(action="admin_agent.tool", result="allowed", target="get_scraper_health").exists()
    assert Source.objects.get().is_active is True


@pytest.mark.django_db
def test_agent_writes_beside_text_carrying_reads_are_denied_for_that_reason(monkeypatch):
    """SEC-28: TestModel calls every tool in one step, text-carrying reads included: no write gets through."""
    from asgiref.sync import async_to_sync

    admin = _super("a@x.com")
    _source("a")
    monkeypatch.setattr("apps.intelligence.agent.get_bedrock_model", lambda *_a, **_k: TestModel())
    async_to_sync(admin_agent.create_admin_agent().run)(
        "go", deps=admin_agent.AdminDeps(admin_id=admin.pk, admin_email=admin.email))
    assert not ApprovalRequest.objects.exists()
    assert AuditEvent.objects.filter(action="admin_agent.tool", result="denied",
                                     reason__contains="untrusted_text_read_in_run").exists()
    assert Source.objects.get().is_active is True


@pytest.mark.django_db
def test_duty_task_writes_one_deduped_report_and_respects_kill_switch():
    from apps.intelligence.tasks import admin_agent_duty

    _source()
    assert admin_agent_duty("scraping_health") == {"duty": "scraping_health"}
    admin_agent_duty("scraping_health")
    note = AdminNotification.objects.get(entity_ref="admin_agent:scraping_health")
    assert note.count == 2 and "Sources" in note.body
    for key in admin_agent.DUTIES:
        assert admin_agent_duty(key) == {"duty": key}
    FeatureFlag.objects.update_or_create(key="admin_agent", defaults={"label": "a", "is_enabled": False})
    assert admin_agent_duty("churn_risk") == {"skipped": "kill_switch_off"}
    assert admin_agent_duty("nope") == {"skipped": "unknown_duty"}


@pytest.mark.django_db
def test_console_endpoints_are_permission_gated():
    c = APIClient()
    c.force_authenticate(_plain("p@x.com"))
    assert c.get("/api/v1/admin-api/copilot/tools/").status_code == 403
    assert c.post("/api/v1/admin-api/copilot/duties/", {"duty": "scraping_health"}, format="json").status_code == 403
    c.force_authenticate(_super("a@x.com"))
    r = c.get("/api/v1/admin-api/copilot/tools/")
    assert r.status_code == 200, r.content
    tools = r.json()["data"]["tools"]
    assert {t["class"] for t in tools} == {"read", "draft", "reversible_write", "sensitive_write"}
    ok = c.post("/api/v1/admin-api/copilot/duties/", {"duty": "scraping_health"}, format="json")
    assert ok.status_code == 200 and "Sources" in ok.json()["data"]["report"]
    assert c.post("/api/v1/admin-api/copilot/duties/", {"duty": "x"}, format="json").status_code == 400
    assert AuditEvent.objects.filter(action="admin_agent.duty", result="allowed").exists()


@pytest.mark.django_db
def test_duties_list_shows_schedule_and_latest_report_and_matches_beat():
    from apps.intelligence.admin_agent_console import DUTY_SCHEDULE
    from apps.intelligence.tasks import admin_agent_duty
    from config.celery import app as celery_app

    _source()
    admin_agent_duty("scraping_health")
    c = APIClient()
    c.force_authenticate(_super("sched@x.com"))
    rows = {d["key"]: d for d in c.get("/api/v1/admin-api/copilot/duties/").json()["data"]["duties"]}
    assert set(rows) == set(admin_agent.DUTIES) == set(DUTY_SCHEDULE)
    assert rows["scraping_health"]["schedule"] == "daily" and "Sources" in rows["scraping_health"]["last_report"]
    assert rows["churn_risk"]["last_run"] is None and rows["churn_risk"]["last_report"] == ""
    beat = {v["args"][0]: v["schedule"] for v in celery_app.conf.beat_schedule.values()
            if v["task"] == "intelligence.admin_agent_duty"}
    for key, cadence in DUTY_SCHEDULE.items():  # weekly beat entries carry a day_of_week
        assert (cadence == "weekly") == (str(beat[key].day_of_week) != "{0, 1, 2, 3, 4, 5, 6}"), key


@pytest.mark.django_db
def test_chat_passes_page_context_and_returns_the_approvals_the_run_filed(monkeypatch):
    from types import SimpleNamespace

    seen = {}

    class StubAgent:
        def run(self, message, deps):
            # The tool runs when the view calls run(), before its event loop starts: same thread as the test DB.
            seen["deps"] = deps
            run_admin_tool(deps.admin_id, "propose_pause_source", {"source": "wuzzuf", "reason": "dead"})

            async def done():
                return SimpleNamespace(output="Filed it.", usage=None)

            return done()

    FeatureFlag.objects.update_or_create(key="admin_agent", defaults={"label": "a", "is_enabled": True})
    monkeypatch.setattr(admin_agent, "get_admin_agent", lambda: StubAgent())
    _source()
    other = ApprovalRequest.objects.count()
    c = APIClient()
    admin = _super("ctx@x.com")
    c.force_authenticate(admin)
    r = c.post("/api/v1/admin-api/copilot/chat/", {"message": "pause it", "context": {
        "module": "sources", "record": "source:7"}}, format="json")
    assert r.status_code == 200, r.content
    body = r.json().get("data", r.json())
    assert seen["deps"].module == "sources" and seen["deps"].record == "source:7"
    assert len(body["approvals"]) == 1 and ApprovalRequest.objects.count() == other + 1
    from apps.intelligence.models import AIUsage

    row = AIUsage.objects.get(feature="admin_agent")
    assert row.staff_id == admin.pk and row.user_id is None and row.task == "fast"
    a = body["approvals"][0]
    assert a["id"] == ApprovalRequest.objects.latest("pk").pk and a["status"] == "pending" and "Wuzzuf" in a["summary"]

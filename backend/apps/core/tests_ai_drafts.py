"""P01 'Admin AI operator' rule: AI-written content is a draft and goes live only through the approvals queue."""
import datetime
from io import StringIO
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.core import ai_drafts, approvals
from apps.core.models import AdminRoleAssignment, ApprovalRequest, AuditEvent, FeatureFlag
from apps.intelligence.llm_plugin import LLMResponse
from apps.jobs import job_summary
from apps.jobs.models import Company, Job, JobAISummary

User = get_user_model()
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _job(slug="ai-1"):
    company = Company.objects.create(name="Acme", slug=f"acme-{slug}")
    return Job.objects.create(
        company=company, title="Backend Engineer", slug=slug, location="Remote", location_type="remote",
        industry="technology", experience_level="senior", description="You will build APIs.",
        source_url="https://board.example/l/1", direct_apply_url="https://acme.example/" + slug,
        apply_url_verified=True, posted_at=datetime.date.today(), quality_state="direct_verified")


def _boss():
    return User.objects.create_user(email=f"boss-{User.objects.count()}@example.test", password=None, is_superuser=True)


def _client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def _generate(job):
    with mock.patch.object(job_summary, "has_route", return_value=True), \
            mock.patch("apps.intelligence.gateway.generate", return_value=LLMResponse(content="- Build APIs", model="m-1")):
        return job_summary.generate_summary(job, "en")


def _public_summary(slug):
    FeatureFlag.objects.update_or_create(key="new_job_page", defaults={"label": "x", "is_enabled": True})
    body = APIClient().get(f"/api/v1/jobs/{slug}/").json()
    return (body.get("data", body))["ai_summary"]


def test_generated_summary_is_a_draft_with_a_pending_approval():
    row = _generate(_job())
    req = ApprovalRequest.objects.get(action="job_summary.publish")
    assert req.status == "pending" and req.requested_by_id is None and req.payload["summary_id"] == row.pk
    assert _public_summary("ai-1") is None
    assert AuditEvent.objects.filter(action="approvals.request", target__contains="job_summary.publish").exists()


def test_regenerating_does_not_queue_a_second_request():
    job = _job()
    _generate(job)
    _generate(job)
    assert ApprovalRequest.objects.filter(action="job_summary.publish").count() == 1


def test_approval_needs_a_reason_then_publishes_and_is_audited():
    row = _generate(_job())
    req = ApprovalRequest.objects.get(action="job_summary.publish")
    c = _client(_boss())
    url = f"/api/v1/admin-api/approvals/{req.pk}/decide/"
    r = c.post(url, {"approve": True, "note": " "}, format="json")
    assert r.status_code == 400 and r.json()["errors"]["code"] == "reason_required"
    assert _public_summary("ai-1") is None
    r = c.post(url, {"approve": True, "note": "reads well"}, format="json")
    assert r.status_code == 200 and r.json()["data"]["status"] == "executed"
    assert _public_summary("ai-1")["text"] == row.summary
    assert AuditEvent.objects.filter(action="approvals.approve", reason="reads well").exists()


def test_rejection_keeps_it_hidden_and_needs_a_reason():
    _generate(_job())
    req = ApprovalRequest.objects.get(action="job_summary.publish")
    c = _client(_boss())
    url = f"/api/v1/admin-api/approvals/{req.pk}/decide/"
    assert c.post(url, {"approve": False, "note": ""}, format="json").status_code == 400
    assert c.post(url, {"approve": False, "note": "inaccurate"}, format="json").status_code == 200
    assert _public_summary("ai-1") is None


def test_a_role_without_jobs_moderate_cannot_approve():
    _generate(_job())
    req = ApprovalRequest.objects.get(action="job_summary.publish")
    u = User.objects.create_user(email="fin@example.test", password=None)
    AdminRoleAssignment.objects.create(user=u, role="content_reviewer")
    r = _client(u).post(f"/api/v1/admin-api/approvals/{req.pk}/decide/", {"approve": True, "note": "ok ok"}, format="json")
    assert r.status_code == 403
    assert _public_summary("ai-1") is None


def test_switch_off_shows_summaries_as_before():
    _generate(_job())
    FeatureFlag.objects.update_or_create(key="ai_content_approval", defaults={"label": "x", "is_enabled": False})
    assert _public_summary("ai-1")["text"] == "- Build APIs"


def test_approvals_list_labels_the_draft_and_carries_a_preview():
    _generate(_job())
    rows = _client(_boss()).get("/api/v1/admin-api/approvals/?status=pending").json()["data"]["results"]
    row = next(r for r in rows if r["action"] == "job_summary.publish")
    assert row["ai_draft"] is True
    assert row["preview"]["kind"] == "text" and row["preview"]["after"] == "- Build APIs"
    assert "build apis" in row["preview"]["before"].lower() and row["requested_by"] == ""


def test_other_actions_are_not_labelled_as_ai_drafts():
    approvals.create_request(user=_boss(), action="export.large", payload={}, summary="big export")
    rows = _client(_boss()).get("/api/v1/admin-api/approvals/").json()["data"]["results"]
    assert next(r for r in rows if r["action"] == "export.large")["ai_draft"] is False


def test_winback_and_admin_agent_actions_are_ai_drafts():
    from apps.analytics import winback

    winback.register()
    assert approvals.ACTIONS["winback.send"].ai_draft is True
    assert all(a.ai_draft for k, a in approvals.ACTIONS.items() if k.startswith("admin_agent."))
    assert any(k.startswith("admin_agent.") for k in approvals.ACTIONS)


def test_skill_translation_command_saves_nothing_on_the_skills():
    from apps.skills.models import Skill

    s1 = Skill.objects.create(name="Python", esco_uri="u:py")
    s2 = Skill.objects.create(name="SQL", esco_uri="u:sql")
    fake = mock.Mock()
    fake.generate_with_haiku.return_value = '["بايثون", "إس كيو إل"]'
    with mock.patch("apps.skills.management.commands.generate_arabic_translations.get_ai_service", return_value=fake), \
            mock.patch("apps.skills.management.commands.generate_arabic_translations.time.sleep"):
        call_command("generate_arabic_translations", "--limit", "10", stdout=StringIO())
    s1.refresh_from_db()
    assert s1.name_ar == ""  # a draft: nothing is saved before approval
    req = ApprovalRequest.objects.get(action="skills.translate_ar")
    assert {i["name_ar"] for i in req.payload["items"]} == {"بايثون", "إس كيو إل"}
    c = _client(_boss())
    r = c.post(f"/api/v1/admin-api/approvals/{req.pk}/decide/", {"approve": True, "note": "checked"}, format="json")
    assert r.status_code == 200
    s1.refresh_from_db()
    s2.refresh_from_db()
    assert (s1.name_ar, s2.name_ar) == ("بايثون", "إس كيو إل")


def test_an_approval_never_overwrites_a_name_staff_set_meanwhile():
    from apps.skills.models import Skill

    s = Skill.objects.create(name="Go", esco_uri="u:go")
    req = ai_drafts.request_skill_translations([(s.pk, "غو")])
    Skill.objects.filter(pk=s.pk).update(name_ar="لغة غو")
    approvals.decide(approval_id=req.pk, approver=_boss(), approve=True, note="ok")
    s.refresh_from_db()
    assert s.name_ar == "لغة غو"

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


def test_preview_only_for_a_viewer_with_the_approve_permission_and_never_raw_payloads():
    _generate(_job("pv-1"))
    approvals.register(approvals.ApprovalAction(
        key="admin_agent.test_view", request_permission="jobs.moderate", approve_permission="jobs.moderate",
        execute=lambda r: {}, risk="medium", ai_draft=True))
    try:
        approvals.create_request(user=None, action="admin_agent.test_view", payload={"email": "x@y.test"}, summary="s")
        approvers = User.objects.create_user(email="only-approvals@example.test", password=None)
        from apps.core.models import CustomRole
        role = CustomRole.objects.create(name="Approvals only", permissions=["approvals.decide"])
        AdminRoleAssignment.objects.create(user=approvers, role=f"custom:{role.pk}")
        url = "/api/v1/admin-api/approvals/?status=pending"
        weak = {r["action"]: r for r in _client(approvers).get(url).json()["data"]["results"]}
        assert weak["job_summary.publish"]["preview"] is None
        full = {r["action"]: r for r in _client(_boss()).get(url).json()["data"]["results"]}
        assert full["job_summary.publish"]["preview"]["kind"] == "text"
        assert full["admin_agent.test_view"]["preview"] is None
        assert "x@y.test" not in str(weak) + str(full)
    finally:
        approvals.ACTIONS.pop("admin_agent.test_view", None)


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


# ── bulk decisions, backlog command, lazy queueing ──────────────────────────

BULK = "/api/v1/admin-api/approvals/bulk-decide/"


def _drafts(n):
    rows = []
    for i in range(n):
        rows.append(_generate(_job(slug=f"bulk-{i}")))
    return rows


def test_bulk_approve_gives_each_item_its_own_audit_row_and_publishes():
    rows = _drafts(3)
    ids = list(ApprovalRequest.objects.filter(action="job_summary.publish").values_list("pk", flat=True))
    r = _client(_boss()).post(BULK, {"action": "job_summary.publish", "approve": True, "note": "batch reviewed",
                                     "ids": ids}, format="json")
    assert r.status_code == 200, r.content
    assert r.json()["data"] == {"action": "job_summary.publish", "requested": 3, "decided": 3, "refused": {}}
    assert AuditEvent.objects.filter(action="approvals.approve", reason="batch reviewed").count() == 3
    assert all(_public_summary(f"bulk-{i}") for i in range(3))
    assert rows[0].job_id


def test_bulk_all_pending_rejects_and_hides():
    _drafts(2)
    r = _client(_boss()).post(BULK, {"action": "job_summary.publish", "approve": False, "note": "not accurate",
                                     "all_pending": True}, format="json")
    assert r.json()["data"]["decided"] == 2
    assert not ApprovalRequest.objects.filter(action="job_summary.publish", status="pending").exists()
    assert _public_summary("bulk-0") is None


def test_bulk_all_pending_is_capped_at_500():
    from datetime import timedelta
    from django.utils import timezone

    ApprovalRequest.objects.bulk_create([
        ApprovalRequest(action="job_summary.publish", summary="x", payload={"summary_id": i},
                        expires_at=timezone.now() + timedelta(days=1)) for i in range(503)])
    with mock.patch("apps.core.approvals.decide") as decide:
        r = _client(_boss()).post(BULK, {"action": "job_summary.publish", "approve": True, "note": "ok ok",
                                         "all_pending": True}, format="json")
    assert r.json()["data"]["requested"] == 500 and decide.call_count == 500


@pytest.mark.parametrize("body", [
    {"action": "export.large", "approve": True, "note": "okay", "all_pending": True},   # not an AI draft
    {"action": "nope", "approve": True, "note": "okay", "all_pending": True},
    {"action": "job_summary.publish", "approve": True, "note": "  ", "all_pending": True},
    {"action": "job_summary.publish", "note": "okay", "all_pending": True},
    {"action": "job_summary.publish", "approve": True, "note": "okay", "ids": []},
    {"action": "job_summary.publish", "approve": True, "note": "okay", "ids": ["1"]},
])
def test_bulk_bad_input_refused(body):
    assert _client(_boss()).post(BULK, body, format="json").status_code == 400


def test_bulk_refuses_high_risk_and_unlisted_ai_drafts():
    from apps.analytics import winback

    winback.register()
    approvals.register(approvals.ApprovalAction(
        key="admin_agent.test_write", request_permission="jobs.moderate", approve_permission="jobs.moderate",
        execute=lambda r: {}, risk="medium", ai_draft=True))
    try:
        for key in ("winback.send", "admin_agent.test_write"):
            r = _client(_boss()).post(BULK, {"action": key, "approve": True, "note": "okay", "all_pending": True},
                                      format="json")
            assert r.status_code == 400 and r.json()["errors"]["code"] == "bad_action", key
    finally:
        approvals.ACTIONS.pop("admin_agent.test_write", None)


def test_bulk_mixed_types_refused_and_other_roles_refused():
    _generate(_job())
    other = approvals.create_request(user=_boss(), action="export.large", payload={}, summary="x")
    sid = ApprovalRequest.objects.get(action="job_summary.publish").pk
    r = _client(_boss()).post(BULK, {"action": "job_summary.publish", "approve": True, "note": "okay",
                                     "ids": [sid, other.pk]}, format="json")
    assert r.status_code == 400 and r.json()["errors"]["code"] == "mixed_types"
    u = User.objects.create_user(email="bulk-fin@example.test", password=None)
    AdminRoleAssignment.objects.create(user=u, role="content_reviewer")
    assert _client(u).post(BULK, {"action": "job_summary.publish", "approve": True, "note": "okay",
                                  "all_pending": True}, format="json").status_code == 403


def test_bulk_counts_refusals_without_stopping():
    _drafts(2)
    ids = list(ApprovalRequest.objects.filter(action="job_summary.publish").values_list("pk", flat=True))
    ApprovalRequest.objects.filter(pk=ids[0]).update(status="rejected")  # already decided
    r = _client(_boss()).post(BULK, {"action": "job_summary.publish", "approve": True, "note": "okay", "ids": ids},
                              format="json")
    assert r.json()["data"]["decided"] == 1 and r.json()["data"]["refused"] == {"already_decided": 1}


def test_bulk_audit_failure_returns_the_partial_counts_with_the_503():
    _drafts(3)
    ids = list(ApprovalRequest.objects.filter(action="job_summary.publish").order_by("pk").values_list("pk", flat=True))
    real = approvals.decide
    calls = []

    def flaky(**kw):
        calls.append(kw["approval_id"])
        if len(calls) == 3:
            raise approvals.AuditWriteFailed
        return real(**kw)

    with mock.patch("apps.core.approvals.decide", side_effect=flaky):
        r = _client(_boss()).post(BULK, {"action": "job_summary.publish", "approve": True, "note": "okay",
                                         "ids": ids}, format="json")
    assert r.status_code == 503 and r.json()["errors"]["code"] == "audit_unavailable"
    assert r.json()["data"] == {"action": "job_summary.publish", "requested": 3, "decided": 2, "refused": {},
                                "stopped": True}
    assert ApprovalRequest.objects.filter(action="job_summary.publish", status="executed").count() == 2


def test_list_filters_by_type():
    _generate(_job())
    approvals.create_request(user=_boss(), action="export.large", payload={}, summary="x")
    rows = _client(_boss()).get("/api/v1/admin-api/approvals/?action=job_summary.publish").json()["data"]["results"]
    assert {r["action"] for r in rows} == {"job_summary.publish"}


def _old_summary(slug="old-1"):
    return JobAISummary.objects.create(job=_job(slug=slug), language="en", summary="- Old text")


def test_a_job_page_read_never_queues_an_approval_request():
    old = _old_summary()
    assert _public_summary("old-1") is None
    cache.clear()
    assert _public_summary("old-1") is None
    assert not ApprovalRequest.objects.filter(action="job_summary.publish").exists()
    _run("backfill_summary_approvals", "--apply")
    assert ApprovalRequest.objects.get(action="job_summary.publish").payload["summary_id"] == old.pk


def test_the_published_flag_is_cached_and_cleared_by_the_approval(django_assert_num_queries):
    row = _generate(_job("pc-1"))
    assert ai_drafts.is_summary_published(row.pk) is False
    with django_assert_num_queries(0):
        assert ai_drafts.is_summary_published(row.pk) is False
    req = ApprovalRequest.objects.get(action="job_summary.publish")
    approvals.decide(approval_id=req.pk, approver=_boss(), approve=True, note="checked")
    assert ai_drafts.is_summary_published(row.pk) is True


def test_a_rejected_summary_is_not_queued_again():
    old = _old_summary("old-2")
    ApprovalRequest.objects.create(action="job_summary.publish", summary="x", status="rejected",
                                   payload={"summary_id": old.pk}, expires_at=old.generated_at)
    _public_summary("old-2")
    _run("backfill_summary_approvals", "--apply")
    assert ApprovalRequest.objects.filter(action="job_summary.publish").count() == 1


def _run(*args):
    out = StringIO()
    call_command(*args, stdout=out)
    return out.getvalue()


def test_pending_ai_drafts_prints_counts_and_changes_nothing():
    _generate(_job())
    _old_summary("old-3")
    before = ApprovalRequest.objects.count()
    text = _run("pending_ai_drafts")
    assert "job_summary.publish: 1" in text and "skills.translate_ar: 0" in text
    assert "no approval request yet: 1" in text and "switch ai_content_approval: on" in text
    assert ApprovalRequest.objects.count() == before


def test_backfill_is_a_dry_run_by_default_and_capped():
    for i in range(3):
        _old_summary(f"bf-{i}")
    assert "DRY RUN: 3 of 3" in _run("backfill_summary_approvals")
    assert ApprovalRequest.objects.count() == 0
    assert "Queued 2 of 3" in _run("backfill_summary_approvals", "--apply", "--limit", "2")
    assert ApprovalRequest.objects.filter(action="job_summary.publish").count() == 2
    assert "Queued 1 of 1" in _run("backfill_summary_approvals", "--apply")
    with pytest.raises(Exception):
        _run("backfill_summary_approvals", "--limit", "501")

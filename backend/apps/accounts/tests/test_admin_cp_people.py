"""Admin control plane, people area (U-people): user directory, privacy operations, read-only records, filters.

Covers spec 01 requirement 7, spec 04 requirement 2, master spec 5.1 to 5.3 and 21.4, spec 08 requirement 2.
"""
from datetime import timedelta

import pytest
from django.apps import apps
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AdminRoleAssignment, AdminUserNote, AuditEvent
from apps.legal.models import (
    LegalHold, PolicyDocument, PolicyVersion, PrivacyRequest, PrivacyRequestEvent,
)

User = get_user_model()
PEOPLE_APPS = ("accounts", "users", "profiles", "notifications", "emails", "outreach", "career", "assessment",
               "resume", "salary", "skills", "interviews", "legal", "events")
NOT_REGISTERED = ("accounts.StaffMFA", "accounts.ExtensionToken")


@pytest.fixture(autouse=True)
def _plain_static():
    from django.test import override_settings

    with override_settings(STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage"):
        yield


def _staff(email, *, role="admin", superuser=False, assign=None):
    u = User.objects.create_user(email=email, password="Str0ng-pass-123!", role=role, first_name="A", last_name="B")
    u.is_staff, u.is_superuser = True, superuser
    u.save(update_fields=["is_staff", "is_superuser"])
    for role_key in ([assign] if isinstance(assign, str) else (assign or [])):
        AdminRoleAssignment.objects.create(user=u, role=role_key, granted_by=u)
    return u


def _client(user):
    c = Client()
    c.force_login(user)
    return c


@pytest.fixture
def boss(db):
    return _staff("boss@example.test")


@pytest.fixture
def analyst(db):
    """May open the admin (django_admin.access) but holds no people-area code."""
    return _staff("analyst@example.test", role="jobseeker", assign="tech_operator")


@pytest.fixture
def person(db):
    return User.objects.create_user(email="person@example.test", password="Str0ng-pass-123!", role="jobseeker",
                                    first_name="Pat", last_name="Person")


def _models():
    return sorted((m for m in admin.site._registry if m._meta.app_label in PEOPLE_APPS),
                  key=lambda m: m._meta.label)


def _url(model, kind, *args):
    return reverse(f"admin:{model._meta.app_label}_{model._meta.model_name}_{kind}", args=args)


def _post_action(c, model, action, pks, reason=""):
    return c.post(_url(model, "changelist"), {"action": action, "_selected_action": [str(p) for p in pks],
                                              "reason": reason, "usam_bulk_confirmed": "1"}, follow=True)


def _messages(resp):
    return [str(m) for m in resp.context["messages"]]


# ── registration ──────────────────────────────────────────────────────────────
REQUIRED = [
    "users.UserProfile", "users.RecommendationFeedback", "notifications.CampaignTemplate",
    "notifications.CampaignSend", "notifications.CampaignDelivery", "career.CareerGoal", "career.CareerGoalAction",
    "career.CoverLetter", "career.LearningResource", "career.OnboardingProgress", "career.CareerBrain",
    "interviews.InterviewQuestion", "interviews.InterviewSession", "events.EventLog", "legal.PrivacyRequest",
    "legal.PolicyVersion", "legal.LegalHold",
]


@pytest.mark.parametrize("label", REQUIRED)
def test_missing_models_are_registered(label):
    import config.urls  # noqa: F401  (runs upgrade_admin_site)

    assert apps.get_model(label) in admin.site._registry


@pytest.mark.parametrize("label", NOT_REGISTERED)
def test_secret_holding_models_stay_out_of_the_admin(label):
    assert apps.get_model(label) not in admin.site._registry


def test_every_people_model_has_search_and_list_setup():
    import config.urls  # noqa: F401

    weak = []
    for m in _models():
        ma = admin.site._registry[m]
        if not ma.search_fields or not ma.list_display or ma.list_display == ("__str__",):
            weak.append(m._meta.label)
    assert not weak, weak


# ── changelists, roles, search ────────────────────────────────────────────────
@pytest.mark.django_db
@pytest.mark.parametrize("model", _models(), ids=lambda m: m._meta.label)
def test_changelist_search_and_filters_open_for_admin_and_refuse_a_role_without_the_code(model, boss, analyst):
    c = _client(boss)
    assert c.get(_url(model, "changelist")).status_code == 200
    assert c.get(_url(model, "changelist"), {"q": "zzz"}).status_code == 200
    assert _client(analyst).get(_url(model, "changelist")).status_code == 403


@pytest.mark.django_db
def test_changelists_render_rows_for_every_people_model_with_data(boss, person):
    from apps.career.models import CareerGoal, CareerGoalAction
    from apps.events.models import EventLog
    from apps.interviews.models import InterviewQuestion, InterviewSession
    from apps.notifications.models import CampaignDelivery, CampaignSend, CampaignTemplate
    from apps.users.models import UserProfile

    UserProfile.objects.create(user=person)
    tpl = CampaignTemplate.objects.create(name="t", subject_en="s", body_en="b", subject_ar="س", body_ar="ب")
    send = CampaignSend.objects.create(template=tpl, segment_id=1, kind="marketing", audience_size=1)
    CampaignDelivery.objects.create(send=send, user=person)
    goal = CareerGoal.objects.create(user=person, title="Goal")
    CareerGoalAction.objects.create(goal=goal, title="Act")
    s = InterviewSession.objects.create(user=person)
    InterviewQuestion.objects.create(session=s, question_index=0, question_text="Q?")
    EventLog.objects.create(event_type="login", category="auth", user=person, data={"version": 2})
    c = _client(boss)
    for model in (UserProfile, CampaignTemplate, CampaignSend, CampaignDelivery, CareerGoal, CareerGoalAction,
                  InterviewSession, InterviewQuestion, EventLog):
        r = c.get(_url(model, "changelist"))
        assert r.status_code == 200, model
        assert r.context["cl"].result_count == 1, model
    # detail pages
    assert c.get(_url(InterviewSession, "change", s.pk)).status_code == 200
    assert c.get(_url(CareerGoal, "change", goal.pk)).status_code == 200
    assert c.get(_url(CampaignTemplate, "add")).status_code == 200


# ── read-only records refuse writes ───────────────────────────────────────────
@pytest.mark.django_db
def test_read_only_models_refuse_add_and_change(boss, person):
    from apps.career.models import CareerBrain, OnboardingProgress
    from apps.events.models import EventLog
    from apps.notifications.models import CampaignDelivery, CampaignSend, CampaignTemplate
    from apps.users.models import RecommendationFeedback

    c = _client(boss)
    tpl = CampaignTemplate.objects.create(name="t", subject_en="s", body_en="b", subject_ar="س", body_ar="ب")
    send = CampaignSend.objects.create(template=tpl, segment_id=1, kind="marketing")
    rows = [
        RecommendationFeedback.objects.create(user=person, job=_job(), signal="view"),
        CampaignSend.objects.get(pk=send.pk),
        CampaignDelivery.objects.create(send=send, user=person),
        OnboardingProgress.objects.create(user=person),
        CareerBrain.objects.create(user=person),
        EventLog.objects.create(event_type="login", category="auth"),
    ]
    for row in rows:
        model = type(row)
        assert c.get(_url(model, "add")).status_code == 403, model
        assert c.post(_url(model, "add"), {}).status_code == 403, model
        assert c.post(_url(model, "change", row.pk), {}).status_code == 403, model
        assert c.post(_url(model, "delete", row.pk), {"post": "yes"}).status_code == 403, model
        assert c.get(_url(model, "change", row.pk)).status_code == 200, model  # viewing is allowed


def _job():
    import datetime

    from apps.jobs.models import Company, Job

    company, _ = Company.objects.get_or_create(name="Acme", defaults={"slug": "acme"})
    return Job.objects.create(
        company=company, title="Dev", slug="dev-1", location="Cairo", location_type="onsite",
        industry="technology", experience_level="mid", description="d", source_url="https://acme.example/j/1",
        posted_at=datetime.date.today(), quality_state="active",
    )


# ── user directory ────────────────────────────────────────────────────────────
@pytest.mark.django_db
def test_user_page_shows_roles_mfa_last_login_and_no_password_hash(boss, person):
    from apps.accounts.mfa import start_enrolment

    person.is_staff = True
    person.save(update_fields=["is_staff"])
    start_enrolment(person)
    c = _client(boss)
    changelist = c.get(_url(User, "changelist"))
    body = changelist.content.decode()
    assert changelist.status_code == 200 and "person@example.test" in body and "Started, not confirmed" in body
    change = c.get(_url(User, "change", person.pk))
    html = change.content.decode()
    assert change.status_code == 200
    assert person.password not in html and "pbkdf2" not in html and 'name="password"' not in html
    assert "Started, not confirmed" in html


@pytest.mark.django_db
def test_user_filters_open_and_drop_off_flags_pick_the_right_people(boss):
    now = timezone.now()
    old_no_cv = User.objects.create_user(email="oldnocv@example.test", password="x", role="jobseeker")
    new_user = User.objects.create_user(email="new@example.test", password="x", role="jobseeker")
    stale = User.objects.create_user(email="stale@example.test", password="x", role="jobseeker")
    User.objects.filter(pk=old_no_cv.pk).update(created_at=now - timedelta(days=20), last_login=now)
    User.objects.filter(pk=stale.pk).update(created_at=now - timedelta(days=60), last_login=now - timedelta(days=40))
    c = _client(boss)
    url = _url(User, "changelist")

    def emails(**params):
        r = c.get(url, params)
        assert r.status_code == 200, params
        return {u.email for u in r.context["cl"].result_list}

    assert "new@example.test" not in emails(dropoff="no_cv_3d")
    assert {"oldnocv@example.test", "stale@example.test"} <= emails(dropoff="no_cv_3d")
    assert "oldnocv@example.test" in emails(dropoff="no_apply_14d")
    assert "new@example.test" not in emails(dropoff="no_apply_14d")
    assert emails(dropoff="inactive_30d") >= {"stale@example.test"}
    assert "oldnocv@example.test" not in emails(dropoff="inactive_30d")
    # the other filters answer 200 and narrow
    assert new_user.email in emails(mfa="off")
    assert not emails(mfa="on")
    assert new_user.email in emails(plan="none")
    assert emails(role="jobseeker")
    assert emails(status="active", is_active__exact="1")
    assert emails(date_joined__gte=(now - timedelta(days=1)).strftime("%Y-%m-%d"))
    assert emails(last_login__lte=now.strftime("%Y-%m-%d"))


@pytest.mark.django_db
def test_plan_filter_matches_live_subscriptions(boss, person):
    from apps.core.models import SubscriptionPlan, UserSubscription

    plan = SubscriptionPlan.objects.create(name="Pro")
    UserSubscription.objects.create(user=person, plan=plan, status="active")
    r = _client(boss).get(_url(User, "changelist"), {"plan": str(plan.pk)})
    assert [u.email for u in r.context["cl"].result_list] == [person.email]


# ── user actions ──────────────────────────────────────────────────────────────
@pytest.mark.django_db
def test_suspend_needs_a_reason_then_suspends_signs_out_and_is_audited(boss, person):
    c = _client(boss)
    r = _post_action(c, User, "suspend_users", [person.pk], reason="")
    person.refresh_from_db()
    assert person.is_active and any("reason" in m for m in _messages(r))
    r = _post_action(c, User, "suspend_users", [person.pk], reason="abuse report 123")
    person.refresh_from_db()
    assert not person.is_active
    row = AuditEvent.objects.filter(action="users.suspend", target=f"user:{person.pk}").get()
    assert row.reason == "abuse report 123" and row.actor_email == boss.email
    assert row.before == {"is_active": True} and row.after == {"is_active": False}
    _post_action(c, User, "reactivate_users", [person.pk], reason="resolved")
    person.refresh_from_db()
    assert person.is_active and AuditEvent.objects.filter(action="users.reactivate").exists()


@pytest.mark.django_db
def test_nobody_suspends_themselves_and_only_a_super_admin_changes_staff(boss):
    c = _client(boss)
    _post_action(c, User, "suspend_users", [boss.pk], reason="test")
    boss.refresh_from_db()
    assert boss.is_active
    other = _staff("other-admin@example.test")
    _post_action(c, User, "suspend_users", [other.pk], reason="test")
    other.refresh_from_db()
    assert other.is_active  # a plain admin cannot change a staff account
    sup = _staff("sup@example.test", superuser=True)
    _post_action(_client(sup), User, "suspend_users", [other.pk], reason="test")
    other.refresh_from_db()
    assert not other.is_active


@pytest.mark.django_db
def test_password_reset_sends_the_normal_email_and_never_shows_a_password(boss, person):
    mail.outbox.clear()
    c = _client(boss)
    r = _post_action(c, User, "send_password_reset", [person.pk], reason="user locked out")
    assert len(mail.outbox) == 1 and mail.outbox[0].to == [person.email]
    assert "reset-password?uid=" in mail.outbox[0].body
    assert person.password not in r.content.decode()
    assert AuditEvent.objects.filter(action="users.password_reset_sent", target=f"user:{person.pk}").exists()
    mail.outbox.clear()
    _post_action(c, User, "send_password_reset", [person.pk], reason="")
    assert not mail.outbox


@pytest.mark.django_db
def test_add_note_keeps_the_note_and_shows_it_on_the_user_page(boss, person):
    c = _client(boss)
    _post_action(c, User, "add_note", [person.pk], reason="called, will upload CV Friday")
    note = AdminUserNote.objects.get(user=person)
    assert note.author == boss and AuditEvent.objects.filter(action="users.note").exists()
    assert "will upload CV Friday" in c.get(_url(User, "change", person.pk)).content.decode()


@pytest.mark.django_db
def test_ban_and_restore_still_write_activity_log(boss, person):
    from apps.core.models import ActivityLog

    c = _client(boss)
    _post_action(c, User, "ban_users", [person.pk])
    person.refresh_from_db()
    assert person.status == "banned" and not person.is_active
    assert ActivityLog.objects.filter(action="ban_user", target_id=str(person.pk)).exists()
    _post_action(c, User, "restore_users", [person.pk])
    person.refresh_from_db()
    assert person.status == "active" and ActivityLog.objects.filter(action="restore_user").exists()


@pytest.mark.django_db
def test_a_role_without_manage_cannot_run_user_actions(analyst, person):
    r = _client(analyst).post(_url(User, "changelist"), {"action": "suspend_users", "_selected_action": [person.pk],
                                                         "reason": "x"})
    assert r.status_code == 403
    person.refresh_from_db()
    assert person.is_active


# ── privacy operations ────────────────────────────────────────────────────────
@pytest.fixture
def request_row(person):
    return PrivacyRequest.objects.create(user=person, request_type="access", due_at=timezone.now() - timedelta(days=1))


@pytest.mark.django_db
def test_privacy_request_flow_uses_the_service_and_needs_reasons(boss, request_row):
    c = _client(boss)
    _post_action(c, PrivacyRequest, "start_review", [request_row.pk])
    request_row.refresh_from_db()
    assert request_row.status == "in_review"
    r = _post_action(c, PrivacyRequest, "complete_requests", [request_row.pk], reason="")
    request_row.refresh_from_db()
    assert request_row.status == "in_review" and any("reason" in m for m in _messages(r))
    _post_action(c, PrivacyRequest, "complete_requests", [request_row.pk], reason="data sent by secure link")
    request_row.refresh_from_db()
    assert request_row.status == "completed" and request_row.resolved_by == boss
    assert request_row.resolution_note == "data sent by secure link"
    events = list(PrivacyRequestEvent.objects.filter(request=request_row).order_by("created_at"))
    assert [e.event_type for e in events] == ["status:in_review", "status:completed"]
    assert AuditEvent.objects.filter(action="legal.privacy_request.completed").exists()
    # completed is final: reject no longer applies
    _post_action(c, PrivacyRequest, "reject_requests", [request_row.pk], reason="late")
    request_row.refresh_from_db()
    assert request_row.status == "completed"


@pytest.mark.django_db
def test_reject_needs_a_reason_and_deletion_waits_for_a_legal_hold(boss, person):
    c = _client(boss)
    req = PrivacyRequest.objects.create(user=person, request_type="other")
    _post_action(c, PrivacyRequest, "reject_requests", [req.pk], reason="")
    req.refresh_from_db()
    assert req.status == "open"
    _post_action(c, PrivacyRequest, "reject_requests", [req.pk], reason="not the account owner")
    req.refresh_from_db()
    assert req.status == "rejected"
    dele = PrivacyRequest.objects.create(user=person, request_type="delete", status="in_review")
    hold = LegalHold.objects.create(reference="H-1", scope_description="s", reason="r", user=person)
    r = _post_action(c, PrivacyRequest, "complete_requests", [dele.pk], reason="done")
    dele.refresh_from_db()
    assert dele.status == "in_review" and any("legal hold" in m for m in _messages(r))
    _post_action(c, LegalHold, "release_holds", [hold.pk], reason="case closed")
    hold.refresh_from_db()
    assert hold.released_at is not None and AuditEvent.objects.filter(action="legal.hold.release").exists()
    _post_action(c, PrivacyRequest, "complete_requests", [dele.pk], reason="done")
    dele.refresh_from_db()
    assert dele.status == "completed"


@pytest.mark.django_db
def test_privacy_request_page_shows_events_read_only_and_cannot_be_added_or_deleted(boss, request_row):
    PrivacyRequestEvent.objects.create(request=request_row, event_type="opened", note="from user")
    c = _client(boss)
    page = c.get(_url(PrivacyRequest, "change", request_row.pk))
    assert page.status_code == 200 and "from user" in page.content.decode()
    assert c.get(_url(PrivacyRequest, "add")).status_code == 403
    assert c.post(_url(PrivacyRequest, "delete", request_row.pk), {"post": "yes"}).status_code == 403
    assert c.get(_url(PrivacyRequest, "changelist"), {"due": "overdue"}).context["cl"].result_count == 1


@pytest.mark.django_db
def test_legal_hold_is_created_with_the_actor_and_never_deleted(boss, person):
    c = _client(boss)
    r = c.post(_url(LegalHold, "add"), {"reference": "H-9", "scope_description": "all", "reason": "claim",
                                        "user": person.pk})
    assert r.status_code == 302
    hold = LegalHold.objects.get(reference="H-9")
    assert hold.created_by == boss
    assert c.post(_url(LegalHold, "delete", hold.pk), {"post": "yes"}).status_code == 403


def _version(status="draft", content="Terms text", label="2026.1", locale="en"):
    doc, _ = PolicyDocument.objects.get_or_create(slug="terms", defaults={"title": "Terms", "doc_type": "terms"})
    return PolicyVersion.objects.create(document=doc, version_label=label, locale=locale, status=status,
                                        content_markdown=content)


@pytest.mark.django_db
def test_policy_version_goes_draft_review_approved_active_and_retires_the_old_one(boss):
    old = _version(status="active", label="2025.1")
    new = _version(label="2026.1")
    c = _client(boss)
    _post_action(c, PolicyVersion, "activate_versions", [new.pk])  # not approved yet: refused
    new.refresh_from_db()
    assert new.status == "draft"
    _post_action(c, PolicyVersion, "submit_for_review", [new.pk])
    _post_action(c, PolicyVersion, "approve_versions", [new.pk])
    new.refresh_from_db()
    assert new.status == "approved" and new.approved_by == boss
    _post_action(c, PolicyVersion, "activate_versions", [new.pk])
    new.refresh_from_db()
    old.refresh_from_db()
    assert new.status == "active" and old.status == "retired" and old.retired_at is not None
    assert AuditEvent.objects.filter(action="legal.policy_version.activate", target=f"legal.PolicyVersion:{new.pk}")


@pytest.mark.django_db
def test_activation_is_blocked_for_unresolved_markers_and_empty_text(boss):
    from apps.legal import services

    marked = _version(status="approved", content=f"Contact {services.UNRESOLVED_MARKER}", label="m")
    empty = _version(status="approved", content="  ", label="e")
    c = _client(boss)
    r = _post_action(c, PolicyVersion, "activate_versions", [marked.pk, empty.pk])
    marked.refresh_from_db()
    empty.refresh_from_db()
    assert marked.status == "approved" and empty.status == "approved"
    assert len([m for m in _messages(r) if "Cannot activate" in m]) == 2


@pytest.mark.django_db
def test_a_reviewer_can_submit_but_not_approve_or_activate(person):
    reviewer = _staff("rev@example.test", role="jobseeker", assign=["content_reviewer", "tech_operator"])
    v = _version()
    c = _client(reviewer)
    _post_action(c, PolicyVersion, "submit_for_review", [v.pk])
    v.refresh_from_db()
    assert v.status == "in_review"
    r = _post_action(c, PolicyVersion, "approve_versions", [v.pk])
    v.refresh_from_db()
    assert v.status == "in_review" and any("publish role" in m for m in _messages(r))


@pytest.mark.django_db
def test_only_a_draft_policy_version_can_be_edited_or_deleted(boss):
    frozen = _version(status="in_review", label="f")
    draft = _version(label="d")
    c = _client(boss)
    page = c.get(_url(PolicyVersion, "change", frozen.pk))
    assert page.status_code == 200
    assert "content_markdown" not in page.context["adminform"].form.fields
    assert c.post(_url(PolicyVersion, "delete", frozen.pk), {"post": "yes"}).status_code == 403
    assert "content_markdown" in c.get(_url(PolicyVersion, "change", draft.pk)).context["adminform"].form.fields
    r = c.post(_url(PolicyVersion, "add"), {"document": draft.document_id, "version_label": "n1", "locale": "en",
                                            "jurisdiction": "OTHER", "content_markdown": "x",
                                            "summary_of_changes": ""})
    assert r.status_code == 302
    made = PolicyVersion.objects.get(version_label="n1")
    assert made.status == "draft" and made.created_by == boss


@pytest.mark.django_db
def test_privacy_registers_are_editable_and_retention_review_date_follows_the_period(boss):
    from apps.legal.models import AIProcessingDisclosure, CookieCategory, RetentionPolicy

    c = _client(boss)
    rp = RetentionPolicy.objects.create(data_category="logs", retention_period_days=30)
    r = c.post(_url(RetentionPolicy, "change", rp.pk), {"data_category": "logs", "retention_period_days": 60,
                                                        "description": "", "legal_basis": "", "jurisdiction": "OTHER"})
    assert r.status_code == 302
    rp.refresh_from_db()
    assert rp.retention_period_days == 60 and rp.reviewed_at is not None
    for model in (CookieCategory, AIProcessingDisclosure):
        assert c.get(_url(model, "add")).status_code == 200


# ── events ────────────────────────────────────────────────────────────────────
@pytest.mark.django_db
def test_event_log_filters_by_name_and_version(boss):
    from apps.events.models import EventLog

    EventLog.objects.create(event_type="job_view", category="jobs", data={"version": 2})
    EventLog.objects.create(event_type="job_view", category="jobs", data={"version": 1})
    EventLog.objects.create(event_type="login", category="auth", data={})
    c = _client(boss)
    url = _url(EventLog, "changelist")
    assert c.get(url, {"event_name": "job_view"}).context["cl"].result_count == 2
    assert c.get(url, {"event_version": "2"}).context["cl"].result_count == 1
    assert c.get(url, {"event_version": "none"}).context["cl"].result_count == 1
    body = c.get(url).content.decode()
    assert "job_view" in body and "Unversioned" in body


# ── secrets ───────────────────────────────────────────────────────────────────
@pytest.mark.django_db
def test_no_secret_shows_on_the_people_pages(boss, person):
    from apps.emails.models import EmailAccount

    acct = EmailAccount.objects.create(name="a", email="a@example.test", smtp_host="h", smtp_port=25,
                                       username_enc="user-secret-name", password_enc="smtp-secret-pass")
    c = _client(boss)
    for url in (_url(EmailAccount, "changelist"), _url(EmailAccount, "change", acct.pk),
                _url(User, "change", person.pk)):
        html = c.get(url).content.decode()
        assert "smtp-secret-pass" not in html and "user-secret-name" not in html

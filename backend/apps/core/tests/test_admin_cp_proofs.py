"""Proof tests for built admin control plane features that had no test (audit/ADMIN_CONTROL_PLANE_CHECKLIST.md).

01-1.1b command palette, 01-1.1c environment badge, 01-1.3 /admin/console redirects, 04-3.1b employers screens,
07-4.5 seeded promotions inactive, 08-2.2 named events filterable, M6.1c deny forms, M13.1b company administration,
M13.2c run-now and stop-all, M21.3 media upload refusal, M26 global search respects roles.
"""
import datetime
import io
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, override_settings
from django.urls import reverse

from apps.core import rbac
from apps.core.models import AdminRoleAssignment, AuditEvent, CustomRole, FeatureFlag, Media
from apps.jobs.models import Company, Job, Source

User = get_user_model()
PLAIN_STATIC = "django.contrib.staticfiles.storage.StaticFilesStorage"


@pytest.fixture(autouse=True)
def _settings(tmp_path):
    cache.clear()
    with override_settings(ADMIN_MFA_REQUIRED=False, STATICFILES_STORAGE=PLAIN_STATIC,
                           MEDIA_ROOT=str(tmp_path / "media"), PRIVATE_MEDIA_ROOT=str(tmp_path / "private")):
        yield
    cache.clear()


def _staff(email, *perms, superuser=False):
    """Staff user. With perms: a custom role holding django_admin.access plus exactly these codes."""
    u = User.objects.create_user(email=email, password="Str0ng-pass-123!", role="candidate")
    u.is_staff, u.is_superuser = True, superuser
    u.save(update_fields=["is_staff", "is_superuser"])
    if perms:
        role = CustomRole.objects.create(name=f"role-{email}", permissions=["django_admin.access", *perms])
        AdminRoleAssignment.objects.create(user=u, role=f"{rbac.CUSTOM_PREFIX}{role.pk}")
    return u


def _client(user):
    c = Client()
    c.force_login(user)
    return c


@pytest.fixture
def boss(db):
    return _client(_staff("proof-boss@example.test", superuser=True))


def _audit(action):
    return AuditEvent.objects.filter(action=action).count()


# ── 01-1.1b command palette and M26 global search ────────────────────────────
def _search(c, term, extended=True):
    params = {"s": term, **({"extended": "1"} if extended else {})}
    return c.get(reverse("admin:search"), params)


@pytest.fixture
def records(db):
    co = Company.objects.create(name="Quokka Holdings", slug="quokka", domain="quokka.test")
    Job.objects.create(title="Zebrafish Engineer", slug="zebrafish-1", company=co, location="Cairo",
                       description="d", source_url="https://quokka.test/j/1", posted_at=datetime.date.today(),
                       status="active")
    return co


def test_palette_is_switched_on_for_models_and_the_sidebar():
    from django.conf import settings

    assert settings.UNFOLD["COMMAND"]["search_models"] is True
    assert settings.UNFOLD["SIDEBAR"]["command_search"] is True


def test_palette_returns_records_for_a_role_that_can_see_the_model(records):
    mod = _client(_staff("pal-mod@example.test", "jobs.moderate"))
    body = _search(mod, "zebrafish").content.decode()
    assert "Zebrafish Engineer" in body
    assert "Quokka Holdings" in _search(mod, "quokka").content.decode()


def test_palette_hides_records_of_models_the_role_cannot_see(records):
    ev = _client(_staff("pal-ev@example.test", "employers.view"))  # sees employers, not jobs
    assert "Zebrafish" not in _search(ev, "zebrafish").content.decode()
    assert "Quokka Holdings" not in _search(ev, "quokka").content.decode()
    # the same record is found by the role that holds the code (cache is per user, so no leak between the two)
    mod = _client(_staff("pal-mod2@example.test", "jobs.moderate"))
    assert "Zebrafish Engineer" in _search(mod, "zebrafish").content.decode()


def test_palette_lists_only_models_the_role_can_open(db):
    ev = _client(_staff("pal-ev2@example.test", "employers.view"))
    mod = _client(_staff("pal-mod3@example.test", "jobs.moderate"))
    ev_body = _search(ev, "employer").content.decode()
    assert reverse("admin:employers_employerprofile_changelist") in ev_body
    assert reverse("admin:employers_employerprofile_changelist") not in _search(mod, "employer").content.decode()
    assert reverse("admin:jobs_job_changelist") in _search(mod, "job").content.decode()
    assert reverse("admin:jobs_job_changelist") not in _search(ev, "job").content.decode()


def test_global_search_without_extended_flag_also_respects_the_role(records):
    ev = _client(_staff("gs-ev@example.test", "employers.view"))
    mod = _client(_staff("gs-mod@example.test", "jobs.moderate"))
    assert reverse("admin:jobs_job_changelist") not in _search(ev, "job", extended=False).content.decode()
    assert reverse("admin:jobs_job_changelist") in _search(mod, "job", extended=False).content.decode()


def test_global_search_refuses_anonymous_and_non_staff(db):
    assert Client().get(reverse("admin:search"), {"s": "job"}).status_code == 302
    plain = User.objects.create_user(email="gs-plain@example.test", password="Str0ng-pass-123!", role="candidate")
    assert _search(_client(plain), "job").status_code == 302


def test_a_role_with_only_admin_access_finds_no_records(records):
    nobody = _client(_staff("gs-none@example.test", "django_admin.access"))
    body = _search(nobody, "zebrafish").content.decode()
    assert "Zebrafish" not in body and "Quokka" not in body


# ── 01-1.1c environment badge ────────────────────────────────────────────────
@pytest.mark.parametrize("env,label,style", [("development", "Development", "info"), ("staging", "Staging", "warning"),
                                             ("production", "Production", "danger"), ("qa", "Qa", "info")])
def test_environment_badge_callback_returns_label_and_style(monkeypatch, env, label, style):
    from config.admin_dashboard import environment_callback

    monkeypatch.setenv("DJANGO_ENV", env)
    assert environment_callback(None) == (label, style)


def test_environment_badge_defaults_to_development(monkeypatch):
    from config.admin_dashboard import environment_callback

    monkeypatch.delenv("DJANGO_ENV", raising=False)
    assert environment_callback(None) == ("Development", "info")


def test_environment_badge_is_wired_and_shown_in_the_header(boss, monkeypatch):
    from django.conf import settings

    assert settings.UNFOLD["ENVIRONMENT"] == "config.admin_dashboard.environment_callback"
    monkeypatch.setenv("DJANGO_ENV", "staging")
    assert "Staging" in boss.get(reverse("admin:index")).content.decode()
    monkeypatch.setenv("DJANGO_ENV", "production")
    assert "Production" in boss.get(reverse("admin:index")).content.decode()


# ── 01-1.3 the old console URLs ──────────────────────────────────────────────
@pytest.mark.parametrize("path", ["/admin/console", "/admin/console/", "/admin/console/x", "/admin/console/a/b/c",
                                  "/admin/console/users?page=2"])
def test_old_console_urls_redirect_to_the_admin(db, path):
    for c in (Client(), _client(_staff("con@example.test", superuser=True))):
        r = c.get(path)
        assert r.status_code == 302 and r["Location"] == "/admin/"


# ── 04-3.1b /admin/employers/* open for employers.view and refuse others ─────
EMPLOYER_LISTS = ["employers_employerprofile", "employers_employerteammember", "employers_jobposting",
                  "employers_jobapplication", "employers_talentpool"]


@pytest.mark.parametrize("name", EMPLOYER_LISTS)
def test_employer_screens_open_for_employers_view_and_refuse_others(db, name):
    viewer = _client(_staff("ev-view@example.test", "employers.view"))
    other = _client(_staff("ev-other@example.test", "jobs.moderate", "finance.view", "users.view"))
    url = reverse(f"admin:{name}_changelist")
    assert viewer.get(url).status_code == 200
    assert viewer.get(url + "?q=zzz").status_code == 200
    assert other.get(url).status_code == 403
    r = Client().get(url)
    assert r.status_code == 302 and "login" in r["Location"]


def test_employers_view_is_read_only_and_verify_can_write(db):
    from apps.employers.models import EmployerProfile

    co = Company.objects.create(name="Emp Co", slug="emp-co")
    u = User.objects.create_user(email="emp-owner@example.test", password=None, role="employer")
    ep = EmployerProfile.objects.create(user=u, company=co, job_title="HR")
    viewer = _client(_staff("ev-ro@example.test", "employers.view"))
    assert viewer.get(reverse("admin:employers_employerprofile_change", args=[ep.pk])).status_code == 200
    assert viewer.get(reverse("admin:employers_employerprofile_add")).status_code == 403
    assert viewer.post(reverse("admin:employers_employerprofile_delete", args=[ep.pk]), {"post": "yes"}).status_code == 403
    assert EmployerProfile.objects.filter(pk=ep.pk).exists()
    verifier = _client(_staff("ev-rw@example.test", "employers.verify"))
    assert verifier.get(reverse("admin:employers_employerprofile_changelist")).status_code == 200
    assert verifier.get(reverse("admin:employers_employerprofile_change", args=[ep.pk])).status_code == 200


# ── 07-4.5 every catalogue promotion is seeded inactive ──────────────────────
def test_every_seeded_promotion_is_inactive_and_shown_off_in_the_admin(boss):
    from apps.payments.models import Promotion

    call_command("seed_pricing_catalog", verbosity=0)
    assert Promotion.objects.count() >= 3
    assert not Promotion.objects.filter(is_active=True).exists()
    url = reverse("admin:payments_promotion_changelist")
    total = boss.get(url).context["cl"].result_count
    assert total == Promotion.objects.count()
    assert boss.get(url, {"is_active__exact": "1"}).context["cl"].result_count == 0
    assert boss.get(url, {"is_active__exact": "0"}).context["cl"].result_count == total
    call_command("seed_pricing_catalog", "--force", verbosity=0)  # a forced re-seed does not switch any on
    assert not Promotion.objects.filter(is_active=True).exists()


def test_seeding_does_not_switch_off_or_on_what_an_admin_set(db):
    from apps.payments.models import Promotion

    call_command("seed_pricing_catalog", verbosity=0)
    code = Promotion.objects.first().code
    Promotion.objects.filter(code=code).update(is_active=True)
    call_command("seed_pricing_catalog", verbosity=0)
    assert Promotion.objects.get(code=code).is_active is True
    assert Promotion.objects.filter(is_active=True).count() == 1


# ── 08-2.2 the named events are filterable in the EventLog admin ─────────────
EVENT_NAMES = ["login", "job_view", "save", "skip", "apply_click", "apply_confirmed", "cv_tailor", "rashid_message",
               "interview_session", "upgrade_view", "checkout_start", "payment_success"]


def test_each_named_event_is_listed_in_the_filter_and_filters_to_its_rows(boss):
    from apps.events.models import EventLog

    for name in EVENT_NAMES:
        EventLog.objects.create(event_type=name, category="user", data={"version": 1})
    EventLog.objects.create(event_type="job_view", category="job", data={})
    url = reverse("admin:events_eventlog_changelist")
    page = boss.get(url)
    body = page.content.decode()
    for name in EVENT_NAMES:
        assert f"event_name={name}" in body, name
        cl = boss.get(url, {"event_name": name}).context["cl"]
        assert cl.result_count == (2 if name == "job_view" else 1), name
        assert {e.event_type for e in cl.result_list} == {name}
    assert page.context["cl"].result_count == len(EVENT_NAMES) + 1
    # name and version combine
    assert boss.get(url, {"event_name": "job_view", "event_version": "1"}).context["cl"].result_count == 1


def test_event_log_is_read_only_and_needs_the_audit_view_code(db):
    from apps.events.models import EventLog

    ev = EventLog.objects.create(event_type="login", category="user")
    audit = _client(_staff("ev-aud@example.test", "audit.view"))
    other = _client(_staff("ev-no@example.test", "jobs.moderate"))
    assert audit.get(reverse("admin:events_eventlog_changelist")).status_code == 200
    assert audit.get(reverse("admin:events_eventlog_add")).status_code == 403
    assert audit.post(reverse("admin:events_eventlog_delete", args=[ev.pk]), {"post": "yes"}).status_code == 403
    assert other.get(reverse("admin:events_eventlog_changelist")).status_code == 403


# ── M6.1c deny-rule forms on the roles page ──────────────────────────────────
def _post(c, action, data):
    return c.post(reverse("admin:ops_roles"), {"action": action, **{f"{action}-{k}": v for k, v in data.items()}})


def _deny_flag(on):
    FeatureFlag.objects.update_or_create(key="staff_permission_denies", defaults={"label": "Denies", "is_enabled": on})
    cache.clear()


def test_deny_forms_are_hidden_and_refused_while_the_switch_is_off(boss):
    from apps.core.permission_denies import StaffPermissionDeny

    target = User.objects.create_user(email="deny-t0@example.test", password=None, role="candidate")
    page = boss.get(reverse("admin:ops_roles"))
    assert "Deny one permission to one user" not in page.content.decode()
    r = _post(boss, "deny", {"email": target.email, "permission": "jobs.moderate", "reason": "test"})
    assert r.status_code == 403 and not StaffPermissionDeny.objects.exists()


def test_deny_forms_show_when_on_and_a_deny_is_created_listed_audited_and_removed(boss):
    from apps.core.permission_denies import StaffPermissionDeny

    _deny_flag(True)
    target = _staff("deny-t1@example.test", "jobs.moderate", "system.health")
    assert rbac.has_admin_permission(target, "jobs.moderate")
    body = boss.get(reverse("admin:ops_roles")).content.decode()
    assert "Deny one permission to one user" in body and "Remove a deny rule" in body

    r = _post(boss, "deny", {"email": target.email, "permission": "jobs.moderate", "reason": "under review"})
    assert r.status_code == 302
    d = StaffPermissionDeny.objects.get(user=target, permission="jobs.moderate")
    assert d.reason == "under review" and _audit("roles.deny.set") == 1
    assert not rbac.has_admin_permission(target, "jobs.moderate")  # the deny wins over the role
    assert rbac.has_admin_permission(target, "system.health")  # only that one code is taken away
    assert _client(target).get(reverse("admin:jobs_job_changelist")).status_code == 403
    body = boss.get(reverse("admin:ops_roles")).content.decode()
    assert "Permission deny rules" in body and target.email in body

    r = _post(boss, "undeny", {"deny": d.pk, "reason": "cleared"})
    assert r.status_code == 302 and not StaffPermissionDeny.objects.exists()
    assert _audit("roles.deny.remove") + _audit("roles.deny.delete") >= 1 or AuditEvent.objects.filter(
        action__startswith="roles.deny", reason="cleared").exists()
    assert rbac.has_admin_permission(target, "jobs.moderate")


def test_deny_form_needs_a_reason_a_known_user_and_roles_manage(boss):
    from apps.core.permission_denies import StaffPermissionDeny

    _deny_flag(True)
    target = User.objects.create_user(email="deny-t2@example.test", password=None, role="candidate")
    assert _post(boss, "deny", {"email": target.email, "permission": "jobs.moderate", "reason": ""}).status_code == 200
    r = _post(boss, "deny", {"email": "nobody@example.test", "permission": "jobs.moderate", "reason": "why"})
    assert r.status_code == 200 and not StaffPermissionDeny.objects.exists()
    viewer = _client(_staff("deny-view@example.test", "roles.view"))
    assert "Deny one permission to one user" not in viewer.get(reverse("admin:ops_roles")).content.decode()
    r = _post(viewer, "deny", {"email": target.email, "permission": "jobs.moderate", "reason": "try"})
    assert r.status_code == 403 and not StaffPermissionDeny.objects.exists()


def test_a_deny_cannot_remove_the_last_role_manager(boss):
    _deny_flag(True)
    root = User.objects.get(email="proof-boss@example.test")
    from apps.core.permission_denies import StaffPermissionDeny

    r = _post(boss, "deny", {"email": root.email, "permission": "roles.manage", "reason": "oops"})
    assert r.status_code == 200 and not StaffPermissionDeny.objects.exists()


# ── M13.1b company administration: Company 360 and company actions ───────────
@pytest.fixture
def employer_company(db):
    from apps.employers.models import EmployerProfile, EmployerTeamMember

    co = Company.objects.create(name="Pharaoh Tech", slug="pharaoh-tech", domain="pharaoh.test", is_active=True)
    owner = User.objects.create_user(email="owner@pharaoh.test", password=None, role="employer")
    ep = EmployerProfile.objects.create(user=owner, company=co, job_title="CEO",
                                        verification_requested_at=datetime.datetime.now(datetime.timezone.utc))
    EmployerTeamMember.objects.create(company=co, invite_email="invitee@pharaoh.test", role="recruiter")
    return co, ep


def test_company_360_opens_for_employers_view_with_its_sections(boss, employer_company):
    co, _ep = employer_company
    viewer = _client(_staff("c360-view@example.test", "users.view", "employers.view"))
    url = reverse("admin:company_360", args=[co.pk])
    for c in (boss, viewer):
        r = c.get(url)
        assert r.status_code == 200
        body = r.content.decode()
        for section in ("profile", "verification", "team", "jobs", "applicants", "plan"):
            assert f'id="{section}"' in body, section
        assert "Pharaoh Tech" in body and "owner@pharaoh.test" in body and "invitee@pharaoh.test" in body
    refused = _client(_staff("c360-no@example.test", "jobs.moderate"))
    assert refused.get(url).status_code == 403
    assert boss.get(reverse("admin:company_360", args=[999999])).status_code == 404
    assert Client().get(url).status_code == 302
    assert reverse("admin:company_360", args=[co.pk]) in boss.get(reverse("admin:jobs_company_changelist")).content.decode()


def test_verify_reject_revoke_need_employers_verify_a_reason_and_are_audited(employer_company):
    _co, ep = employer_company
    verifier = _client(_staff("c-verifier@example.test", "employers.verify"))
    viewer = _client(_staff("c-viewer@example.test", "employers.view"))
    approve = reverse("admin:company_action", kwargs={"key": "verification_approve"})
    assert viewer.get(approve + f"?ids={ep.pk}").status_code == 403
    assert viewer.post(approve, {"ids": str(ep.pk), "reason": "try"}).status_code == 403
    ep.refresh_from_db()
    assert not ep.is_verified
    assert verifier.get(approve + f"?ids={ep.pk}").status_code == 200
    assert verifier.post(approve, {"ids": str(ep.pk), "reason": ""}).status_code == 400
    ep.refresh_from_db()
    assert not ep.is_verified and _audit("employers.verification.approve") == 0
    verifier.post(approve, {"ids": str(ep.pk), "reason": "domain matches"})
    ep.refresh_from_db()
    assert ep.is_verified and ep.verified_by_id and _audit("employers.verification.approve") == 1
    verifier.post(reverse("admin:company_action", kwargs={"key": "verification_revoke"}),
                  {"ids": str(ep.pk), "reason": "fraud report"})
    ep.refresh_from_db()
    assert not ep.is_verified and _audit("employers.verification.revoke") == 1
    verifier.post(reverse("admin:company_action", kwargs={"key": "verification_reject"}),
                  {"ids": str(ep.pk), "reason": "documents missing"})
    ep.refresh_from_db()
    assert ep.verification_rejected_at is not None and ep.verification_decision_note == "documents missing"
    assert _audit("employers.verification.reject") == 1


def test_company_claim_approve_and_reject_go_through_the_service(employer_company):
    from apps.jobs.models import CompanyClaim

    co, _ep = employer_company
    claimant = User.objects.create_user(email="claimant@pharaoh.test", password=None, role="employer")
    other = User.objects.create_user(email="claimant2@pharaoh.test", password=None, role="employer")
    approve_me = CompanyClaim.objects.create(company=co, claimant=claimant, evidence_type="admin_manual")
    reject_me = CompanyClaim.objects.create(company=co, claimant=other, evidence_type="document")
    verifier = _client(_staff("claim-verifier@example.test", "employers.verify"))
    verifier.post(reverse("admin:company_action", kwargs={"key": "claim_approve"}),
                  {"ids": str(approve_me.pk), "reason": "call confirmed"})
    approve_me.refresh_from_db()
    assert approve_me.status == "approved" and approve_me.reviewed_by_id and _audit("employers.claim.approve") == 1
    verifier.post(reverse("admin:company_action", kwargs={"key": "claim_reject"}),
                  {"ids": str(reject_me.pk), "reason": "no proof"})
    reject_me.refresh_from_db()
    assert reject_me.status == "rejected" and reject_me.review_note == "no proof"
    assert _audit("employers.claim.reject") == 1


def test_company_actions_are_closed_to_other_roles_and_anonymous(employer_company):
    _co, ep = employer_company
    other = _client(_staff("c-other@example.test", "jobs.moderate", "sources.manage"))
    for key in ("verification_approve", "claim_approve", "blocklist_activate"):
        url = reverse("admin:company_action", kwargs={"key": key})
        assert other.post(url, {"ids": str(ep.pk), "reason": "try"}).status_code == 403
    r = Client().post(reverse("admin:company_action", kwargs={"key": "verification_approve"}),
                      {"ids": str(ep.pk), "reason": "try"})
    assert r.status_code == 302 and "login" in r["Location"]
    ep.refresh_from_db()
    assert not ep.is_verified


# ── M13.2c run-now and stop-all scraping ─────────────────────────────────────
@pytest.fixture
def source(db):
    FeatureFlag.objects.update_or_create(key="scraping", defaults={"label": "Scraping", "is_enabled": True})
    cache.clear()
    return Source.objects.create(name="Pyramid Careers", slug="pyramid-careers", url="https://pyramid.test/careers",
                                 is_active=True, compliance_note="robots and terms reviewed", robots_allowed=True)


def test_run_now_queues_the_task_once_and_writes_an_audit_row(boss, source):
    url = reverse("admin:source_action", kwargs={"key": "source_run_now"})
    with mock.patch("apps.scraper.tasks.scrape_single_source.delay") as delay:
        assert boss.get(url + f"?ids={source.pk}").status_code == 200
        assert boss.post(url, {"ids": str(source.pk), "reason": ""}).status_code == 400
        assert delay.call_count == 0 and _audit("sources.run_now") == 0
        boss.post(url, {"ids": str(source.pk), "reason": "fresh jobs needed"})
    delay.assert_called_once_with(str(source.id))
    assert _audit("sources.run_now") == 1


def test_run_now_is_refused_without_sources_run_while_stopped_or_not_compliant(boss, source):
    url = reverse("admin:source_action", kwargs={"key": "source_run_now"})
    viewer = _client(_staff("run-viewer@example.test", "sources.view"))
    with mock.patch("apps.scraper.tasks.scrape_single_source.delay") as delay:
        assert viewer.post(url, {"ids": str(source.pk), "reason": "try"}).status_code == 403
        FeatureFlag.objects.filter(key="scraping").update(is_enabled=False)
        cache.clear()
        boss.post(url, {"ids": str(source.pk), "reason": "while stopped"})
        FeatureFlag.objects.filter(key="scraping").update(is_enabled=True)
        cache.clear()
        Source.objects.filter(pk=source.pk).update(robots_allowed=False)
        with override_settings(SCRAPER_REQUIRE_COMPLIANCE=True):  # the compliance guard is off by default
            boss.post(url, {"ids": str(source.pk), "reason": "not compliant"})
    assert delay.call_count == 0 and _audit("sources.run_now") == 0


def test_run_now_is_allowed_for_a_role_that_holds_sources_run(source):
    runner = _client(_staff("run-ok@example.test", "sources.run", "sources.view"))
    with mock.patch("apps.scraper.tasks.scrape_single_source.delay") as delay:
        runner.post(reverse("admin:source_action", kwargs={"key": "source_run_now"}),
                    {"ids": str(source.pk), "reason": "scheduled check"})
    assert delay.call_count == 1


def test_stop_all_switches_scraping_off_audits_and_blocks_later_runs(boss, source):
    from apps.core.models import AdminNotification

    url = reverse("admin:source_action", kwargs={"key": "stop_all"})
    assert boss.get(url).status_code == 200
    assert boss.post(url, {"reason": "", "terminate": "0"}).status_code == 400
    assert FeatureFlag.objects.get(key="scraping").is_enabled is True
    with mock.patch("apps.scraper.tasks.scrape_single_source.delay") as delay:
        boss.post(url, {"reason": "bad data coming in", "terminate": "0"})
        assert FeatureFlag.objects.get(key="scraping").is_enabled is False
        assert _audit("sources.stop_all") == 1
        assert AdminNotification.objects.filter(category="scraping", severity="critical").exists()
        cache.clear()
        boss.post(reverse("admin:source_action", kwargs={"key": "source_run_now"}),
                  {"ids": str(source.pk), "reason": "after the stop"})
    assert delay.call_count == 0


def test_stop_all_needs_sources_stop_all_and_does_not_revoke_unless_asked(source):
    manager = _client(_staff("stop-mgr@example.test", "sources.manage", "sources.run"))
    url = reverse("admin:source_action", kwargs={"key": "stop_all"})
    assert manager.post(url, {"reason": "try", "terminate": "0"}).status_code == 403
    assert FeatureFlag.objects.get(key="scraping").is_enabled is True
    stopper = _client(_staff("stop-ok@example.test", "sources.stop_all", "sources.view"))  # view opens the route
    with mock.patch("apps.core.admin_api_sources._revoke_running", return_value=2) as revoke:
        stopper.post(url, {"reason": "pause", "terminate": "0"})
        assert revoke.call_count == 0
        stopper.post(url, {"reason": "emergency", "terminate": "1"})
        assert revoke.call_count == 1
    assert FeatureFlag.objects.get(key="scraping").is_enabled is False


def test_operations_page_shows_the_stop_button_only_to_a_role_that_can_use_it(source):
    stopper = _client(_staff("ops-stop@example.test", "sources.stop_all", "sources.view"))
    viewer = _client(_staff("ops-view@example.test", "sources.view"))
    url = reverse("admin:scraper_operations")
    stop_url = reverse("admin:source_action", kwargs={"key": "stop_all"})
    assert stop_url in stopper.get(url).content.decode()
    assert stop_url not in viewer.get(url).content.decode()


# ── M21.3 upload security at /admin/core/media/add/ ──────────────────────────
ADD_MEDIA = "/admin/core/media/add/"


def _png(size=(4, 4)):
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", size, (10, 56, 54)).save(buf, "PNG")
    return buf.getvalue()


def _upload(c, name, data, content_type="application/octet-stream"):
    return c.post(ADD_MEDIA, {"file": SimpleUploadedFile(name, data, content_type=content_type)})


def test_media_add_url_is_the_django_admin_form(boss):
    assert reverse("admin:core_media_add") == ADD_MEDIA
    assert boss.get(ADD_MEDIA).status_code == 200


def test_svg_is_refused(boss):
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    r = _upload(boss, "logo.svg", svg, "image/svg+xml")
    assert r.status_code == 200 and "not allowed" in r.content.decode()
    assert not Media.objects.exists()


@pytest.mark.parametrize("name,data", [
    ("fake.png", b"GIF89a" + b"\x00" * 64),  # a GIF named .png
    ("shell.png", b"<?php system($_GET['c']); ?>"),  # script with an image name
    ("empty.png", b""),
    ("fake.pdf", _png()),  # a PNG named .pdf
    ("payload.jpg", b"MZ" + b"\x00" * 64),  # an executable named .jpg
])
def test_wrong_magic_bytes_are_refused(boss, name, data):
    r = _upload(boss, name, data)
    assert r.status_code == 200 and not Media.objects.exists()
    assert "errorlist" in r.content.decode() or "errornote" in r.content.decode() or "required" in r.content.decode()


def test_oversize_file_is_refused(boss):
    big = b"\x89PNG\r\n\x1a\n" + b"\x00" * (10 * 1024 * 1024 + 1)
    r = _upload(boss, "big.png", big, "image/png")
    assert r.status_code == 200 and "too large" in r.content.decode()
    assert not Media.objects.exists()


@pytest.mark.parametrize("name", ["run.exe", "page.html", "x.php", "a.png.exe", "doc.docx"])
def test_other_file_types_are_refused(boss, name):
    r = _upload(boss, name, _png())
    assert r.status_code == 200 and not Media.objects.exists()


def test_a_real_png_is_accepted_re_encoded_and_stored_under_a_random_name(boss):
    r = _upload(boss, "../../My Logo.png", _png(), "image/png")
    assert r.status_code == 302
    m = Media.objects.get()
    assert m.mime_type == "image/png" and m.uploaded_by_id
    assert m.file.name.endswith(".png") and "My" not in m.file.name and ".." not in m.file.name
    assert _audit_any("core.media")
    with m.file.open("rb") as fh:
        assert fh.read(8) == b"\x89PNG\r\n\x1a\n"


def _audit_any(prefix):
    return AuditEvent.objects.filter(target__startswith=prefix).exists() or AuditEvent.objects.filter(
        action__icontains="media").exists()


def test_media_upload_needs_the_content_publish_code(db):
    reviewer = _client(_staff("media-rev@example.test", "content.review"))
    assert _upload(reviewer, "ok.png", _png(), "image/png").status_code == 403
    assert not Media.objects.exists()
    publisher = _client(_staff("media-pub@example.test", "content.publish", "content.review"))
    assert _upload(publisher, "ok.png", _png(), "image/png").status_code == 302

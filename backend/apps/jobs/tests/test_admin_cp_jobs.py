"""Admin control plane, jobs area: changelists, pages, reason actions, audit rows, read-only rules, no secrets."""
import datetime

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, override_settings
from django.urls import reverse

from apps.core.models import AdminRoleAssignment, AuditEvent
from apps.jobs.models import (
    Company, CompanyAlias, CompanyIdentityConflict, Job, JobAISummary, JobTag, Source, Tag,
)
from apps.scraper.models import ScraperDeadLetter, SourceCredential, SourceProposal
from apps.verification.models import ApplyLinkSetting, BlockedDomain

User = get_user_model()
PLAIN_STATIC = "django.contrib.staticfiles.storage.StaticFilesStorage"
SECRET = "super-secret-connector-value-123"


@pytest.fixture(autouse=True)
def _settings():
    cache.clear()
    with override_settings(ADMIN_MFA_REQUIRED=False, STATICFILES_STORAGE=PLAIN_STATIC):
        yield


def _staff(email, role=None, superuser=False):
    u = User.objects.create_user(email=email, password="Str0ng-pass-123!", role="candidate")
    u.is_staff, u.is_superuser = True, superuser
    u.save(update_fields=["is_staff", "is_superuser"])
    if role:
        AdminRoleAssignment.objects.create(user=u, role=role, granted_by=u, reason="test")
    return u


def _client(user):
    c = Client()
    c.force_login(user)
    return c


@pytest.fixture
def boss(db):
    return _client(_staff("boss@example.test", superuser=True))


@pytest.fixture
def verifier(db):
    """Has employers.verify but no sources.* and no jobs.moderate."""
    from apps.core.models import CustomRole

    role = CustomRole.objects.create(name="verifier-test", permissions=["django_admin.access", "employers.verify"])
    return _client(_staff("verifier@example.test", role=f"custom:{role.pk}"))


@pytest.fixture
def company(db):
    return Company.objects.create(name="Acme", slug="acme", domain="acme.test")


@pytest.fixture
def source(db):
    return Source.objects.create(name="Acme Careers", slug="acme-careers", url="https://acme.test/careers",
                                 is_active=False)


@pytest.fixture
def job(company, source):
    return Job.objects.create(title="Engineer", slug="engineer-1", company=company, location="Cairo",
                              description="Build things", source_url="https://acme.test/j/1", source=source,
                              posted_at=datetime.date.today(), status="pending", quality_state="pending_review",
                              direct_apply_url="https://acme.test/apply/1")


def _audit(action):
    return AuditEvent.objects.filter(action=action).count()


# ── changelists and search/filter ────────────────────────────────────────────
CHANGELISTS = [
    "jobs_job", "jobs_source", "jobs_company", "jobs_jobtag", "jobs_jobaisummary", "jobs_jobalsoonsource",
    "jobs_applyclick", "jobs_companyalias", "jobs_companyidentityconflict", "jobs_companyclaim",
    "scraper_scraperrun", "scraper_scraperdeadletter", "scraper_sourceproposal", "scraper_sourcecredential",
    "verification_blockeddomain", "verification_applylinksetting", "employers_employerprofile",
    "employers_employerteammember", "employers_talentpool",
]


@pytest.mark.django_db
@pytest.mark.parametrize("name", CHANGELISTS)
def test_changelist_200_for_boss_and_search(boss, name):
    url = reverse(f"admin:{name}_changelist")
    assert boss.get(url).status_code == 200
    assert boss.get(url + "?q=acme").status_code == 200


@pytest.mark.django_db
def test_job_filters_200(boss, job):
    url = reverse("admin:jobs_job_changelist")
    for qs in ("?status__exact=pending", "?quality_state__exact=pending_review", "?apply_url_verified__exact=0",
               "?location_type__exact=remote", "?industry__exact=other", "?experience_level__exact=entry",
               f"?posted_at_from={datetime.date.today():%Y-%m-%d}"):
        assert boss.get(url + qs).status_code == 200, qs


@pytest.mark.django_db
def test_source_filters_200(boss, source):
    url = reverse("admin:jobs_source_changelist")
    for qs in ("?lifecycle_state__exact=active", "?adaptive_allowed__exact=1", "?terms_review_status__exact=pending",
               "?legal_review_status__exact=not_required", "?ats_platform__exact=greenhouse"):
        assert boss.get(url + qs).status_code == 200, qs


@pytest.mark.django_db
def test_role_without_codes_is_refused(verifier):
    for name in ("jobs_job", "jobs_source", "scraper_scraperdeadletter"):
        assert verifier.get(reverse(f"admin:{name}_changelist")).status_code in (302, 403)
    for name in ("scraper_operations", "aggregation_analytics"):
        assert verifier.get(reverse(f"admin:{name}")).status_code in (302, 403)
    assert verifier.get(reverse("admin:employer_verification_queue")).status_code == 200


# ── pages ────────────────────────────────────────────────────────────────────
@pytest.mark.django_db
def test_operations_page_shows_dead_letters_and_anomalies(boss, source):
    ScraperDeadLetter.objects.create(source=source, error="boom: timeout", attempts=3)
    r = boss.get(reverse("admin:scraper_operations"))
    assert r.status_code == 200
    body = r.content.decode()
    assert "boom: timeout" in body and "Acme Careers" in body


@pytest.mark.django_db
def test_analytics_page_200_and_days(boss, source):
    assert boss.get(reverse("admin:aggregation_analytics")).status_code == 200
    assert boss.get(reverse("admin:aggregation_analytics") + "?days=30").status_code == 200


@pytest.mark.django_db
def test_verification_queue_states(boss, company):
    from apps.employers.models import EmployerProfile

    u = User.objects.create_user(email="emp@example.test", password=None, role="employer")
    EmployerProfile.objects.create(user=u, company=company, job_title="HR",
                                   verification_requested_at=datetime.datetime.now(datetime.timezone.utc))
    r = boss.get(reverse("admin:employer_verification_queue"))
    assert r.status_code == 200 and "emp@example.test" in r.content.decode()
    for state in ("verified", "rejected", "all"):
        assert boss.get(reverse("admin:employer_verification_queue") + f"?state={state}").status_code == 200


# ── reason actions write through the existing code and audit ─────────────────
@pytest.mark.django_db
def test_action_form_needs_reason(boss, job):
    url = reverse("admin:jobs_action", kwargs={"key": "job_publish"}) + f"?ids={job.pk}"
    assert boss.get(url).status_code == 200
    r = boss.post(url, {"ids": str(job.pk), "reason": ""})
    assert r.status_code == 400
    job.refresh_from_db()
    assert job.status == "pending"


@pytest.mark.django_db
def test_publish_archive_and_scam_write_audit(boss, job):
    base = reverse("admin:jobs_action", kwargs={"key": "job_publish"})
    boss.post(base, {"ids": str(job.pk), "reason": "looks fine"})
    job.refresh_from_db()
    assert (job.status, job.quality_state) == ("active", "active")
    assert _audit("job.bulk_approve") == 1
    boss.post(reverse("admin:jobs_action", kwargs={"key": "job_archive"}), {"ids": str(job.pk), "reason": "stale"})
    job.refresh_from_db()
    assert (job.status, job.quality_state) == ("archived", "rejected")
    boss.post(reverse("admin:jobs_action", kwargs={"key": "job_scam"}), {"ids": str(job.pk), "reason": "fake employer"})
    job.refresh_from_db()
    assert "marked_scam_by_admin" in job.legitimacy_flags and job.legitimacy_score == 0.0
    assert _audit("job.mark_scam") == 1


@pytest.mark.django_db
def test_changelist_action_redirects_to_reason_form(boss, job):
    r = boss.post(reverse("admin:jobs_job_changelist"),
                  {"action": "publish_jobs", "_selected_action": [job.pk]})
    assert r.status_code == 302 and "/jobs-action/job_publish/" in r["Location"]


@pytest.mark.django_db
def test_enable_source_runs_compliance_check(boss, source, settings):
    url = reverse("admin:source_action", kwargs={"key": "source_enable"})
    boss.post(url, {"ids": str(source.pk), "reason": "approved by legal"})
    source.refresh_from_db()
    from apps.scraper.compliance import SourceNotCompliant, assert_can_activate

    try:
        assert_can_activate(source)
        compliant = True
    except SourceNotCompliant:
        compliant = False
    assert source.is_active is compliant
    if compliant:
        assert _audit("sources.resume") == 1


@pytest.mark.django_db
def test_disable_source_and_dead_letter_dismiss(boss, source):
    Source.objects.filter(pk=source.pk).update(is_active=True)
    boss.post(reverse("admin:source_action", kwargs={"key": "source_disable"}),
              {"ids": str(source.pk), "reason": "noisy"})
    source.refresh_from_db()
    assert source.is_active is False and _audit("sources.pause") == 1
    dl = ScraperDeadLetter.objects.create(source=source, error="x", attempts=3)
    boss.post(reverse("admin:source_action", kwargs={"key": "dead_letter_dismiss"}),
              {"ids": str(dl.pk), "reason": "known issue"})
    dl.refresh_from_db()
    assert dl.status == "dismissed" and _audit("sources.dead_letter_dismiss") == 1


@pytest.mark.django_db
def test_source_is_active_not_editable_and_new_source_starts_paused(boss):
    data = {"name": "New Src", "slug": "new-src", "url": "https://new.test/jobs", "type": "scraper",
            "schedule_cron": "0 */6 * * *", "retry_max": 3, "requires_playwright": "", "adaptive_allowed": "",
            "is_active": "on"}
    boss.post(reverse("admin:jobs_source_add"), data)
    s = Source.objects.filter(slug="new-src").first()
    if s is not None:  # form accepted: it must be paused whatever was posted
        assert s.is_active is False


@pytest.mark.django_db
def test_conflict_dismiss_and_proposal_reject(boss, company):
    other = Company.objects.create(name="ACME Egypt", slug="acme-eg")
    c = CompanyIdentityConflict.objects.create(company=company, other_company=other, reason="domain_vs_name")
    boss.post(reverse("admin:source_action", kwargs={"key": "conflict_dismiss"}),
              {"ids": str(c.pk), "reason": "different firms"})
    c.refresh_from_db()
    assert c.status == "dismissed" and _audit("sources.identity_dismiss") == 1
    p = SourceProposal.objects.create(dedupe_key="d1", name="Foo", origin="common_crawl")
    boss.post(reverse("admin:source_action", kwargs={"key": "proposal_dismiss"}),
              {"ids": str(p.pk), "reason": "not relevant"})
    p.refresh_from_db()
    assert p.status == "dismissed"


@pytest.mark.django_db
def test_employer_verification_approve_and_revoke(verifier, company):
    from apps.employers.models import EmployerProfile

    u = User.objects.create_user(email="emp2@example.test", password=None, role="employer")
    ep = EmployerProfile.objects.create(user=u, company=company, job_title="HR",
                                        verification_requested_at=datetime.datetime.now(datetime.timezone.utc))
    url = reverse("admin:company_action", kwargs={"key": "verification_approve"})
    verifier.post(url, {"ids": str(ep.pk), "reason": "domain matches"})
    ep.refresh_from_db()
    assert ep.is_verified and ep.verification_decision_note == "domain matches"
    assert _audit("employers.verification.approve") == 1
    verifier.post(reverse("admin:company_action", kwargs={"key": "verification_revoke"}),
                  {"ids": str(ep.pk), "reason": "fraud report"})
    ep.refresh_from_db()
    assert not ep.is_verified and _audit("employers.verification.revoke") == 1


@pytest.mark.django_db
def test_blocked_domain_no_delete_and_toggle_with_reason(boss):
    b = BlockedDomain.objects.create(domain="agg.example", reason="Job aggregator: test")
    assert boss.post(reverse("admin:verification_blockeddomain_delete", args=[b.pk]), {"post": "yes"}).status_code == 403
    assert BlockedDomain.objects.filter(pk=b.pk).exists()
    boss.post(reverse("admin:company_action", kwargs={"key": "blocklist_deactivate"}),
              {"ids": str(b.pk), "reason": "false positive"})
    b.refresh_from_db()
    assert b.is_active is False and _audit("blocklist.deactivate") == 1


# ── read-only and singleton rules ────────────────────────────────────────────
@pytest.mark.django_db
def test_job_direct_apply_fields_read_only(boss, job):
    url = reverse("admin:jobs_job_change", args=[job.pk])
    r = boss.get(url)
    assert r.status_code == 200
    form = r.context["adminform"].form
    for f in ("direct_apply_url", "apply_url_verified", "apply_url_checked_at", "apply_url_status_code",
              "quality_state"):
        assert f not in form.fields, f


@pytest.mark.django_db
def test_read_only_models_refuse_writes(boss, job):
    JobAISummary.objects.create(job=job, language="en", summary="s", model_id="m")
    s = JobAISummary.objects.first()
    assert boss.get(reverse("admin:jobs_jobaisummary_add")).status_code == 403
    assert boss.post(reverse("admin:jobs_jobaisummary_change", args=[s.pk]), {"summary": "x"}).status_code in (302, 403)
    s.refresh_from_db()
    assert s.summary == "s"
    assert "AI summary" in boss.get(reverse("admin:jobs_jobaisummary_changelist")).content.decode()
    assert boss.get(reverse("admin:jobs_applyclick_add")).status_code == 403


@pytest.mark.django_db
def test_apply_link_setting_singleton(boss):
    url = reverse("admin:verification_applylinksetting_add")
    assert boss.get(url).status_code == 200
    r = boss.post(url, {"unverified_policy": "hide", "resolver_threshold": "0.9", "require_fresh_check_hours": "0"})
    assert r.status_code == 302 and ApplyLinkSetting.objects.get().pk == 1
    assert boss.get(url).status_code == 403


@pytest.mark.django_db
def test_company_alias_normalized_and_jobtag_inline(boss, company, job):
    url = reverse("admin:jobs_companyalias_add")
    boss.post(url, {"company": company.pk, "kind": "domain", "value": "HTTPS://WWW.Acme.TEST/", "note": ""})
    assert CompanyAlias.objects.get().value == "acme.test"
    tag = Tag.objects.create(name="python", slug="python")
    JobTag.objects.create(job=job, tag=tag)
    assert boss.get(reverse("admin:jobs_job_change", args=[job.pk])).status_code == 200


@pytest.mark.django_db
def test_source_credential_never_shows_secret(boss, source):
    SourceCredential.objects.create(source=source, secret=SECRET)
    c = SourceCredential.objects.get()
    for url in (reverse("admin:scraper_sourcecredential_changelist"),
                reverse("admin:scraper_sourcecredential_change", args=[c.pk])):
        r = boss.get(url)
        assert r.status_code == 200 and SECRET not in r.content.decode()


@pytest.mark.django_db
def test_no_hard_coded_admin_links():
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[2]
    for rel in ("jobs/admin.py", "scraper/admin.py", "events/admin.py"):
        assert "/admin/" not in (root / rel).read_text(), rel

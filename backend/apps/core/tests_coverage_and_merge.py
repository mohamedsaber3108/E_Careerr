"""Spec 03: coverage by country/region group and company merge (candidates, audited merge)."""
from datetime import date, timedelta
from io import StringIO

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import AdminRoleAssignment, AuditEvent, FeatureFlag
from apps.jobs.company_merge import canonical, find_candidates, merge, MergeRefused
from apps.jobs.company_resolution import CompanyResolutionService
from apps.jobs.models import Company, CompanyAlias, CompanyResolutionIdentity, Job, Source
from apps.scraper import coverage

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/admin-api/scraping/"


def _client(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.delete(coverage.CACHE_KEY)


@pytest.fixture
def admin():
    FeatureFlag.objects.update_or_create(key="scraper_control_center", defaults={"label": "x", "is_enabled": True})
    return User.objects.create_user(email="adm-cov@example.test", password=None, role="admin")


def _job(company, n, source=None, state="probably_active", verified=False, remote=False, age_days=0):
    j = Job.objects.create(
        title=f"Job {n}", slug=f"job-{n}", company=company, location="X", location_type="remote" if remote else "onsite",
        industry="technology", experience_level="mid", description="d", source_url="https://x.example.com",
        source=source, posted_at=date.today(), quality_state=state, ats_job_id=f"i{n}", ats_platform="lever",
        apply_url_verified=verified, direct_apply_url="https://acme.example.com/j" if verified else "")
    if age_days:
        Job.objects.filter(pk=j.pk).update(created_at=timezone.now() - timedelta(days=age_days))
    return j


@pytest.fixture
def world():
    co = Company.objects.create(name="Acme", slug="acme")
    eg = Source.objects.create(name="EG", slug="eg", url="https://eg.example.com", type="scraper", is_active=True,
                               country="Egypt")
    sa = Source.objects.create(name="SA", slug="sa", url="https://sa.example.com", type="scraper", is_active=True,
                               country="SA")
    Source.objects.create(name="Paused", slug="paused", url="https://p.example.com", type="scraper", is_active=False,
                          country="EG")
    n = iter(range(1, 100))
    _job(co, next(n), eg, verified=True)
    _job(co, next(n), eg, age_days=30)
    _job(co, next(n), sa, verified=True)
    _job(co, next(n), eg, remote=True)
    _job(co, next(n), None)
    _job(co, next(n), eg, state="expired")  # not visible: never counted
    return co


# ---- coverage ----

def test_country_code_mapping():
    assert [coverage.country_code(x) for x in ("Egypt", " eg ", "KSA", "United Arab Emirates", "France", "")] == \
        ["EG", "EG", "SA", "AE", "FRANCE", ""]
    assert coverage.group_of("SA", False) == "gulf" and coverage.group_of("SA", True) == "remote_global"


def test_compute_numbers(world):
    data = coverage.compute()
    groups = {g["group"]: g for g in data["groups"]}
    assert groups["egypt"]["active_jobs"] == 2 and groups["egypt"]["verified_direct"] == 1
    assert groups["egypt"]["new_7d"] == 1 and groups["egypt"]["verified_share"] == 0.5
    assert groups["gulf"]["active_jobs"] == 1 and groups["gulf"]["verified_share"] == 1.0
    assert groups["remote_global"]["active_jobs"] == 1 and groups["other"]["active_jobs"] == 1  # no-source job
    assert groups["egypt"]["active_sources"] == 1 and groups["gulf"]["active_sources"] == 1
    c = {r["country"]: r for r in data["countries"]}
    assert c["EG"]["active_jobs"] == 3 and c["EG"]["active_sources"] == 1  # remote EG job counts in its country
    assert c[""]["active_jobs"] == 1 and groups["egypt"]["verified_share"] is not None


def test_two_aggregate_queries_not_per_country(world):
    with CaptureQueriesContext(connection) as q:
        coverage.compute()
    assert len(q) == 2


def test_cached_ten_minutes_with_user_free_key(world):
    assert coverage.CACHE_SECONDS == 600 and "user" not in coverage.CACHE_KEY
    first = coverage.get_coverage()
    _job(world, 50, None)
    assert coverage.get_coverage()["generated_at"] == first["generated_at"]
    assert coverage.get_coverage(refresh=True)["generated_at"] != first["generated_at"]


def test_coverage_endpoint_gate_and_permission(world, admin):
    r = _client(admin).get(BASE + "coverage/")
    assert r.status_code == 200 and len(r.json()["data"]["groups"]) == 4
    u = User.objects.create_user(email="v-cov@example.test", password=None)
    AdminRoleAssignment.objects.create(user=u, role="analyst")
    assert _client(u).get(BASE + "coverage/").status_code == 403
    FeatureFlag.objects.update_or_create(key="scraper_control_center", defaults={"label": "x", "is_enabled": False})
    assert _client(admin).get(BASE + "coverage/").status_code == 403


# ---- company merge ----

@pytest.fixture
def pair():
    a = Company.objects.create(name="Acme", slug="acme", domain="acme.com")
    b = Company.objects.create(name="Acme Egypt", slug="acme-egypt", domain="www.ACME.com")
    for n in range(3):
        _job(a, n)
    _job(b, 9)
    CompanyResolutionIdentity.objects.create(company=b, platform="lever", tenant_slug="acme-eg")
    return a, b


def test_candidates_by_domain_and_by_slug(pair):
    a, b = pair
    rows = find_candidates()
    assert len(rows) == 1 and rows[0]["keep"] == a and rows[0]["duplicate"] == b
    assert rows[0]["reasons"][0] == {"reason": "same_domain", "value": "acme.com"}
    c = Company.objects.create(name="Beta", slug="beta")
    d = Company.objects.create(name="Beta Ltd", slug="beta-ltd")
    CompanyResolutionIdentity.objects.create(company=c, platform="lever", tenant_slug="beta")
    CompanyResolutionIdentity.objects.create(company=d, platform="greenhouse", tenant_slug="beta-greenhouse")
    reasons = [x["reason"] for r in find_candidates() for x in r["reasons"]]
    assert "same_board_slug" in reasons


def test_dry_run_command_changes_nothing(pair):
    out = StringIO()
    call_command("company_merge_candidates", stdout=out)
    assert "duplicate Acme Egypt" in out.getvalue() and "Dry run" in out.getvalue()
    assert Company.objects.filter(merged_into__isnull=False).count() == 0


def test_merge_moves_data_keeps_row_and_resolver_follows(pair):
    a, b = pair
    moved = merge(b, a)
    b.refresh_from_db()
    assert b.merged_into == a and Company.objects.filter(pk=b.pk).exists()
    assert Job.objects.filter(company=a).count() == 4 and Job.objects.filter(company=b).count() == 0
    assert CompanyResolutionIdentity.objects.get(tenant_slug="acme-eg").company == a
    assert CompanyAlias.objects.filter(company=a, kind="name", value="acme egypt").exists()
    assert len(moved["job_ids"]) == 1 and canonical(b) == a
    assert find_candidates() == []
    # a later sighting by the old domain resolves to the surviving company
    r = CompanyResolutionService().resolve(platform="greenhouse", tenant_slug="other", company_domain="acme.com")
    assert r.company == a


def test_merge_refuses_unsafe_cases(pair):
    a, b = pair
    with pytest.raises(MergeRefused) as e:
        merge(a, a)
    assert e.value.code == "same_company"
    merge(b, a)
    with pytest.raises(MergeRefused) as e:
        merge(b, a)
    assert e.value.code == "already_merged"
    with pytest.raises(MergeRefused) as e:
        merge(a, b)  # b is merged into a: cannot merge a into b
    assert e.value.code == "target_merged"


def test_merge_refuses_when_duplicate_has_other_related_data(pair):
    from apps.jobs.models import CompanyClaim

    a, b = pair
    user = User.objects.create_user(email="claimant@example.test", password=None)
    CompanyClaim.objects.create(company=b, claimant=user, evidence_type="corporate_email")
    with pytest.raises(MergeRefused) as e:
        merge(b, a)
    assert e.value.code == "has_related_data"
    b.refresh_from_db()
    assert b.merged_into is None and Job.objects.filter(company=b).count() == 1  # rolled back


def test_merge_endpoint_audits_and_rejects_without_reason(pair, admin):
    a, b = pair
    url = BASE + "identity/merge/"
    body = {"duplicate": str(b.uuid), "keep": str(a.uuid)}
    assert _client(admin).post(url, body, format="json").status_code == 400
    r = _client(admin).post(url, {**body, "reason": "same employer"}, format="json")
    assert r.status_code == 200 and r.json()["data"]["jobs_moved"] == 1
    ev = AuditEvent.objects.get(action="sources.company_merge")
    assert ev.target == f"company:{b.uuid}" and ev.after["kept"] == str(a.uuid)
    assert _client(admin).post(url, {**body, "reason": "again"}, format="json").status_code == 409
    listing = _client(admin).get(BASE + "identity/merge-candidates/")
    assert listing.status_code == 200 and listing.json()["data"]["results"] == []


def test_merge_endpoint_needs_manage_permission_and_flag(pair, admin):
    a, b = pair
    u = User.objects.create_user(email="v-merge@example.test", password=None)
    AdminRoleAssignment.objects.create(user=u, role="analyst")
    r = _client(u).post(BASE + "identity/merge/", {"duplicate": str(b.uuid), "keep": str(a.uuid), "reason": "x"},
                        format="json")
    assert r.status_code == 403
    b.refresh_from_db()
    assert b.merged_into is None

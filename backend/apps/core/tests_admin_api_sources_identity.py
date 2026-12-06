"""03-scraping tasks 9/10: company identity review queue and per-source health cards."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import AdminRoleAssignment, AuditEvent, FeatureFlag
from apps.jobs.models import Company, CompanyAlias, CompanyIdentityConflict, CompanyResolutionIdentity, Source
from apps.scraper.models import ScraperRun

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/admin-api/scraping/"


def _client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def flag_on():
    FeatureFlag.objects.update_or_create(key="scraper_control_center", defaults={"label": "x", "is_enabled": True})


@pytest.fixture
def admin():
    return User.objects.create_user(email="adm-id@example.test", password=None, role="admin")


@pytest.fixture
def viewer():
    u = User.objects.create_user(email="viewer-id@example.test", password=None)
    AdminRoleAssignment.objects.create(user=u, role="analyst")
    return u


@pytest.fixture
def conflict():
    a = Company.objects.create(name="Acme", slug="acme", domain="acme.com")
    b = Company.objects.create(name="Acme Egypt", slug="acme-egypt", domain="acme.eg")
    CompanyResolutionIdentity.objects.create(company=a, platform="lever", tenant_slug="acme-eg")
    return CompanyIdentityConflict.objects.create(
        platform="lever", tenant_slug="acme-eg", company=a, other_company=b, reason="domain_vs_name")


def test_flag_off_and_permission(admin, viewer, conflict, flag_on):
    FeatureFlag.objects.filter(key="scraper_control_center").update(is_enabled=False)
    assert _client(admin).get(BASE + "identity/conflicts/").status_code == 403
    FeatureFlag.objects.filter(key="scraper_control_center").update(is_enabled=True)
    assert _client(viewer).get(BASE + "identity/conflicts/").status_code == 403
    r = _client(viewer).post(BASE + f"identity/conflicts/{conflict.uuid}/resolve/",
                             {"action": "dismiss", "reason": "x"}, format="json")
    assert r.status_code == 403


def test_list_open_conflicts(flag_on, admin, conflict):
    r = _client(admin).get(BASE + "identity/conflicts/")
    assert r.status_code == 200
    rows = r.json()["data"]["results"]
    assert [x["uuid"] for x in rows] == [str(conflict.uuid)]
    assert rows[0]["other_company"]["name"] == "Acme Egypt"


def test_resolve_needs_reason_and_valid_action(flag_on, admin, conflict):
    url = BASE + f"identity/conflicts/{conflict.uuid}/resolve/"
    assert _client(admin).post(url, {"action": "link"}, format="json").status_code == 400
    assert _client(admin).post(url, {"action": "nope", "reason": "x"}, format="json").status_code == 400


def test_link_creates_aliases_and_audit(flag_on, admin, conflict):
    r = _client(admin).post(BASE + f"identity/conflicts/{conflict.uuid}/resolve/",
                            {"action": "link", "reason": "same employer"}, format="json")
    assert r.status_code == 200 and r.json()["data"]["status"] == "linked"
    assert set(CompanyAlias.objects.filter(company=conflict.company).values_list("kind", "value")) == {
        ("name", "acme egypt"), ("domain", "acme.eg")}
    assert AuditEvent.objects.filter(action="sources.identity_link").exists()
    again = _client(admin).post(BASE + f"identity/conflicts/{conflict.uuid}/resolve/",
                                {"action": "dismiss", "reason": "x"}, format="json")
    assert again.status_code == 409


def test_reassign_repoints_tenant(flag_on, admin, conflict):
    r = _client(admin).post(BASE + f"identity/conflicts/{conflict.uuid}/resolve/",
                            {"action": "reassign", "reason": "wrong employer"}, format="json")
    assert r.status_code == 200
    ident = CompanyResolutionIdentity.objects.get(platform="lever", tenant_slug="acme-eg")
    assert ident.company == conflict.other_company


def test_dismiss_changes_nothing(flag_on, admin, conflict):
    r = _client(admin).post(BASE + f"identity/conflicts/{conflict.uuid}/resolve/",
                            {"action": "dismiss", "reason": "different firms"}, format="json")
    assert r.json()["data"]["status"] == "dismissed"
    assert CompanyAlias.objects.count() == 0


def test_alias_add_normalizes_and_rejects_duplicates(flag_on, admin, conflict):
    body = {"company": str(conflict.company.uuid), "kind": "domain", "value": "https://www.ACME.io/x", "reason": "r"}
    r = _client(admin).post(BASE + "identity/aliases/", body, format="json")
    assert r.status_code == 201 and r.json()["data"]["value"] == "acme.io"
    assert _client(admin).post(BASE + "identity/aliases/", body, format="json").status_code == 409
    listed = _client(admin).get(BASE + f"identity/aliases/?company={conflict.company.uuid}")
    assert len(listed.json()["data"]["results"]) == 1
    bad = dict(body, kind="other")
    assert _client(admin).post(BASE + "identity/aliases/", bad, format="json").status_code == 400


def test_source_health_cards(flag_on, admin):
    now = timezone.now()
    s = Source.objects.create(name="Acme Careers", slug="acme-careers", url="https://acme.example.com/jobs",
                              is_active=True, type="scraper", last_success_at=now - timedelta(hours=6))
    Source.objects.create(name="Idle", slug="idle", url="https://idle.example.com", is_active=True, type="scraper")
    ScraperRun.objects.create(source=s, started_at=now, fetched=40, created=10, errors=0,
                              direct_apply_candidates=10, direct_apply_verified=8)
    ScraperRun.objects.create(source=s, started_at=now, fetched=20, created=0, errors=2,
                              direct_apply_candidates=0, direct_apply_verified=0)
    rows = {r["name"]: r for r in _client(admin).get(BASE + "source-health/").json()["data"]["results"]}
    a = rows["Acme Careers"]
    assert (a["runs"], a["failed_runs"], a["fetched"], a["new_jobs"]) == (2, 1, 60, 10)
    assert a["yield_per_run"] == 5.0 and a["verified_link_rate"] == 0.8
    assert 5.9 <= a["freshness_hours"] <= 6.2
    assert rows["Idle"]["freshness_hours"] is None and rows["Idle"]["verified_link_rate"] is None

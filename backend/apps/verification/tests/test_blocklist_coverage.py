"""Aggregator blocklist for Egypt, the Gulf and global boards: migration data, matching and admin control."""
import importlib

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.core.models import AdminRoleAssignment, AuditEvent
from apps.verification import models as vm
from apps.verification.models import ApprovedATS, BlockedDomain, is_blocked_domain

User = get_user_model()
pytestmark = pytest.mark.django_db
mig = importlib.import_module("apps.verification.migrations.0007_aggregator_blocklist_regions")


@pytest.fixture(autouse=True)
def _fresh_cache():
    vm.clear_blocked_cache()
    yield
    vm.clear_blocked_cache()


# ---- migration data ----

@pytest.mark.parametrize("url", [
    # Egypt
    "https://wuzzuf.net/jobs/p/1", "https://jobs.wuzzuf.net/x", "https://forasna.com/job/1", "https://www.bayt.com/en/egypt/jobs/",
    "https://akhtaboot.com/en/jobs", "https://jobzella.com/jobs/1", "https://olx.com.eg/ad/job-1", "https://careerjet.com.eg/jobad/1",
    # Gulf
    "https://www.naukrigulf.com/job-1", "https://www.gulftalent.com/jobs/1", "https://tanqeeb.com/jobs/1", "https://drjobpro.com/job/1",
    "https://laimoon.com/jobs/1", "https://www.monstergulf.com/j/1", "https://dubai.dubizzle.com/jobs/", "https://www.dubizzle.com/uae/",
    # global
    "https://jooble.org/desc/1", "https://eg.jooble.org/desc/1", "https://talent.com/view?id=1", "https://www.adzuna.com/details/1",
    "https://www.careerjet.com/jobad/1", "https://www.simplyhired.com/job/1", "https://www.monster.com/job/1",
    "https://www.glassdoor.com/job-listing/1", "https://www.ziprecruiter.com/c/x/job/1", "https://www.linkedin.com/jobs/view/1",
    "https://www.indeed.com/viewjob?jk=1", "https://jora.com/job/1", "https://neuvoo.com/view/1", "https://jobrapido.com/j/1",
    "https://www.jobisjob.com/x", "https://bebee.com/job/1", "https://mitula.com/job/1",
])
def test_known_aggregators_are_blocked_after_the_migrations(url):
    # 0003, 0004 and 0007 data is present in the test database (migrations run)
    assert is_blocked_domain(url), url


@pytest.mark.parametrize("url", [
    "https://boards.greenhouse.io/acme", "https://jobs.lever.co/acme", "https://acme.example.com/careers",
    "https://apply.workable.com/acme", "https://acme.recruitee.com/", "https://careers.acme.com.eg/jobs/1",
    "https://notindeed.com/jobs", "https://indeed.example.com/jobs", "https://monster.energy/careers",
    "https://monsterenergy.com/careers", "https://goodlinkedin.com",
])
def test_employer_and_ats_hosts_are_not_blocked(url):
    assert not is_blocked_domain(url), url


def test_the_migration_adds_only_what_it_lists_and_is_idempotent():
    domains = [d for d, _ in mig.NEW_BLOCKED]
    assert len(domains) == len(set(domains))
    assert BlockedDomain.objects.filter(domain__in=domains).count() == len(domains)
    for domain, reason in mig.NEW_BLOCKED:
        assert ": " in reason and len(reason) > 12  # "<category>: <note>"
    mig.forwards(__import__("django.apps", fromlist=["apps"]).apps, None)  # running it again changes nothing
    assert BlockedDomain.objects.filter(domain__in=domains).count() == len(domains)


def test_reverse_removes_only_rows_the_migration_added():
    from django.apps import apps

    mine = [d for d, _ in mig.NEW_BLOCKED]
    older = set(BlockedDomain.objects.exclude(domain__in=mine).values_list("domain", flat=True))
    BlockedDomain.objects.filter(domain="jora.com").update(reason="edited by an admin")  # no longer ours
    BlockedDomain.objects.create(domain="manual-extra.example", reason="added by hand")
    mig.backwards(apps, None)
    assert not BlockedDomain.objects.filter(domain__in=[d for d in mine if d != "jora.com"]).exists()
    assert BlockedDomain.objects.filter(domain="jora.com").exists()
    assert BlockedDomain.objects.filter(domain="manual-extra.example").exists()
    assert older <= set(BlockedDomain.objects.values_list("domain", flat=True))  # nothing older was removed
    assert BlockedDomain.objects.filter(domain="indeed.com").exists() and BlockedDomain.objects.filter(domain="wellfound.com").exists()


def test_earlier_migrations_were_not_touched():
    m3 = importlib.import_module("apps.verification.migrations.0003_populate_blocked_domains")
    m4 = importlib.import_module("apps.verification.migrations.0004_populate_additional_blocked_domains")
    assert ("indeed.com", "Job aggregator") in m3.BLOCKED
    assert all(d not in dict(mig.NEW_BLOCKED) for d, _ in m3.BLOCKED + m4.NEW_BLOCKED)


# ---- matching ----

def test_country_domains_subdomains_and_prefixes_are_matched():
    for host in ("indeed.com.eg", "eg.indeed.com", "m.indeed.com.eg", "www.indeed.com.eg", "INDEED.AE", "https://m.indeed.co.uk/x",
                 "ae.indeed.com", "sa.indeed.com", "indeed.qa", "https://www.indeed.com.eg:443/viewjob?jk=1"):
        assert is_blocked_domain(host), host
    for host in ("indeed", "indeed.jobs.example.com", "indeed.energy", "myindeed.com.eg", "indeed-careers.example.com"):
        assert not is_blocked_domain(host), host


def test_wildcard_needs_a_real_suffix_and_an_inactive_entry_does_not_block():
    BlockedDomain.objects.create(domain="acmeboard.*", reason="Job aggregator: test")
    vm.clear_blocked_cache()
    assert is_blocked_domain("acmeboard.com.eg") and is_blocked_domain("jobs.acmeboard.ae")
    assert not is_blocked_domain("acmeboard.example.com") and not is_blocked_domain("acmeboard")
    BlockedDomain.objects.filter(domain="acmeboard.*").update(is_active=False)
    vm.clear_blocked_cache()
    assert not is_blocked_domain("acmeboard.ae")


# ---- admin control ----

BASE = "/api/v1/admin-api/blocklist/domains/"


def _client(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


@pytest.fixture
def admin():
    return User.objects.create_user(email="adm-bl@example.test", password=None, role="admin")


@pytest.fixture
def viewer():
    u = User.objects.create_user(email="v-bl@example.test", password=None)
    AdminRoleAssignment.objects.create(user=u, role="analyst")
    return u


def test_list_search_and_permissions(admin, viewer):
    r = _client(admin).get(BASE + "?q=indeed")
    assert r.status_code == 200
    rows = r.json()["data"]["results"]
    assert {"indeed.com", "indeed.*"} <= {x["domain"] for x in rows}
    assert next(x for x in rows if x["domain"] == "indeed.*")["wildcard"] is True
    assert _client(viewer).get(BASE).status_code == 403
    assert _client(viewer).post(BASE, {"domain": "x.example", "reason": "r"}, format="json").status_code == 403


def test_add_needs_a_reason_validates_audits_and_takes_effect_at_once(admin):
    c = _client(admin)
    assert c.post(BASE, {"domain": "newboard.example.eg"}, format="json").status_code == 400
    for bad in ("", "localhost", "has space.com", "https://", "com.eg", "a_b.com"):
        assert c.post(BASE, {"domain": bad, "reason": "r"}, format="json").status_code == 400, bad
    assert not is_blocked_domain("https://jobs.newboard.example.eg/x")
    r = c.post(BASE, {"domain": "https://www.NewBoard.example.eg/jobs", "reason": "reposts Egyptian jobs"}, format="json")
    assert r.status_code == 201 and r.json()["data"]["domain"] == "newboard.example.eg"
    assert is_blocked_domain("https://jobs.newboard.example.eg/x")  # cache cleared, no 5-minute wait
    ev = AuditEvent.objects.get(action="blocklist.add")
    assert ev.reason == "reposts Egyptian jobs" and ev.target == "blocked_domain:newboard.example.eg"
    assert c.post(BASE, {"domain": "newboard.example.eg", "reason": "again"}, format="json").status_code == 409


def test_an_entry_that_would_block_an_ats_host_is_refused(admin):
    c = _client(admin)
    for entry in ("greenhouse.io", "boards.greenhouse.io", "lever.co", "myworkdayjobs.com", "greenhouse.*"):
        r = c.post(BASE, {"domain": entry, "reason": "oops"}, format="json")
        assert r.status_code == 409 and r.json()["errors"]["code"] == "ats_conflict", entry
    ApprovedATS.objects.create(domain="newats.example.com", name="NewATS")
    assert c.post(BASE, {"domain": "example.com", "reason": "oops"}, format="json").status_code == 409
    assert not BlockedDomain.objects.filter(domain__in=["greenhouse.io", "lever.co", "example.com"]).exists()


def test_deactivate_keeps_the_row_needs_a_reason_audits_and_unblocks(admin):
    c = _client(admin)
    entry = BlockedDomain.objects.create(domain="oldboard.example.eg", reason="Job aggregator: test")
    vm.clear_blocked_cache()
    assert is_blocked_domain("oldboard.example.eg")
    url = BASE + f"{entry.uuid}/deactivate/"
    assert c.post(url, {}, format="json").status_code == 400
    r = c.post(url, {"reason": "not an aggregator after all"}, format="json")
    assert r.status_code == 200 and r.json()["data"]["is_active"] is False
    assert BlockedDomain.objects.filter(pk=entry.pk).exists()  # never deleted
    assert not is_blocked_domain("oldboard.example.eg")  # inactive rows are ignored at once
    ev = AuditEvent.objects.get(action="blocklist.deactivate")
    assert ev.before["is_active"] is True and ev.after["is_active"] is False and ev.reason == "not an aggregator after all"
    assert c.post(url, {"reason": "x"}, format="json").status_code == 409


def test_reactivate_blocks_again_and_adding_a_switched_off_domain_points_to_it(admin):
    c = _client(admin)
    entry = BlockedDomain.objects.create(domain="paused.example.eg", reason="Job aggregator: test", is_active=False)
    assert not is_blocked_domain("paused.example.eg")
    dup = c.post(BASE, {"domain": "paused.example.eg", "reason": "again"}, format="json")
    assert dup.status_code == 409 and dup.json()["errors"]["code"] == "inactive_exists"
    r = c.post(BASE + f"{entry.uuid}/activate/", {"reason": "it reposts jobs"}, format="json")
    assert r.status_code == 200 and r.json()["data"]["is_active"] is True
    assert is_blocked_domain("paused.example.eg")
    assert AuditEvent.objects.filter(action="blocklist.activate").exists()
    assert c.post(BASE + f"{entry.uuid}/activate/", {"reason": "x"}, format="json").status_code == 409


def test_activating_an_entry_that_would_block_an_ats_host_is_refused_and_unknown_ids_404(admin):
    import uuid

    c = _client(admin)
    bad = BlockedDomain.objects.create(domain="lever.co", reason="typo", is_active=False)
    r = c.post(BASE + f"{bad.uuid}/activate/", {"reason": "x"}, format="json")
    assert r.status_code == 409 and r.json()["errors"]["code"] == "ats_conflict"
    bad.refresh_from_db()
    assert bad.is_active is False
    assert c.post(BASE + f"{uuid.uuid4()}/deactivate/", {"reason": "x"}, format="json").status_code == 404


def test_no_delete_route_exists_and_the_endpoints_need_manage(admin, viewer):
    entry = BlockedDomain.objects.create(domain="keepme.example.eg", reason="Job aggregator: test")
    assert _client(admin).delete(BASE + f"{entry.uuid}/", {"reason": "x"}, format="json").status_code in (404, 405)
    assert BlockedDomain.objects.filter(pk=entry.pk).exists()
    assert _client(viewer).post(BASE + f"{entry.uuid}/deactivate/", {"reason": "x"}, format="json").status_code == 403

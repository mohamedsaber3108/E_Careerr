"""P04 (spec 02 req 1.2, 2.2, 3.4; spec 06 req 3.2): policy switch, threshold, source_url, assisted limit, release gate."""
import datetime

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core.models import AdminNotification, AuditEvent, FeatureFlag
from apps.jobs.models import Company, Job
from apps.jobs.visibility import public_visible_jobs
from apps.verification import models as vmodels
from apps.verification import policy
from apps.verification.models import ApplyLinkSetting

pytestmark = pytest.mark.django_db
User = get_user_model()
URL = "/api/v1/admin-api/apply-link-policy/"


@pytest.fixture(autouse=True)
def _fresh():
    cache.clear()
    vmodels._blocked_cache = None
    yield
    cache.clear()
    vmodels._blocked_cache = None


def _job(slug, *, url="https://acme.example/careers/1", verified=True, **extra):
    company = Company.objects.create(name=f"Acme {slug}", slug=f"acme-{slug}")
    fields = dict(
        company=company, title="Backend Engineer", slug=slug, location="Remote",
        location_type="remote", industry="technology", experience_level="senior",
        description="Test", source_url="https://board.example/l/1",
        direct_apply_url=url, apply_url_verified=verified,
        posted_at=datetime.date.today(), quality_state="direct_verified",
    )
    fields.update(extra)
    return Job.objects.create(**fields)


def _admin():
    u = User.objects.create_user(email="p04-admin@example.test", password=None, role="admin")
    c = APIClient()
    c.force_authenticate(u)
    return c


def test_defaults_are_label_and_085():
    assert policy.unverified_policy() == "label"
    assert policy.resolver_threshold() == 0.85


def test_label_keeps_unverified_job_in_public_list_without_apply_flag():
    ok, bad = _job("pol-ok"), _job("pol-bad", verified=False)
    assert set(public_visible_jobs()) == {ok, bad}
    rows = APIClient().get("/api/v1/jobs/").json()
    rows = rows.get("data", rows)
    rows = rows.get("results", rows) if isinstance(rows, dict) else rows
    by_slug = {r["slug"]: r for r in rows}
    assert by_slug["pol-ok"]["can_apply_direct"] is True
    assert by_slug["pol-bad"]["can_apply_direct"] is False


def test_hide_policy_excludes_unverified_from_public_list():
    ok = _job("hide-ok")
    _job("hide-bad", verified=False)
    _job("hide-nourl", url="")
    _job("hide-late", deadline=datetime.date.today() - datetime.timedelta(days=1))
    ApplyLinkSetting.objects.create(pk=1, unverified_policy="hide")
    cache.clear()  # the policy is cached for 30 s; the admin PUT clears it, a direct row write does not
    assert list(public_visible_jobs()) == [ok]
    resp = APIClient().get("/api/v1/jobs/").json()
    text = str(resp)
    assert "hide-ok" in text and "hide-bad" not in text


def test_admin_can_change_policy_audited_and_effective():
    c = _admin()
    assert c.get(URL).json()["data"]["unverified_policy"] == "label"
    r = c.put(URL, {"unverified_policy": "hide", "resolver_threshold": 0.9, "reason": "release gate"}, format="json")
    assert r.status_code == 200, r.content
    assert policy.unverified_policy() == "hide" and policy.resolver_threshold() == 0.9
    assert AuditEvent.objects.filter(action="verification.apply_link_policy.update", result="allowed").exists()


@pytest.mark.parametrize("body", [
    {"unverified_policy": "show", "reason": "x"},
    {"resolver_threshold": 0.1, "reason": "x"},
    {"resolver_threshold": True, "reason": "x"},
    {"unverified_policy": "hide"},
    {"reason": "x"},
])
def test_policy_rejects_bad_input(body):
    assert _admin().put(URL, body, format="json").status_code == 400
    assert not ApplyLinkSetting.objects.exists()


def test_policy_refuses_non_admin():
    u = User.objects.create_user(email="p04-seeker@example.test", password=None, role="jobseeker")
    c = APIClient()
    c.force_authenticate(u)
    assert c.get(URL).status_code in (401, 403)
    assert c.put(URL, {"unverified_policy": "hide", "reason": "x"}, format="json").status_code in (401, 403)


def test_resolver_uses_admin_threshold():
    from apps.scraper.pipeline.employer_resolver import ResolverResult

    r = ResolverResult(url="https://acme.example/j/1", confidence=0.87)
    assert r.accepted
    ApplyLinkSetting.objects.create(pk=1, resolver_threshold=0.9)
    cache.clear()
    assert not r.accepted


def test_reverify_summary_raises_one_admin_notification_per_day():
    from apps.verification.reverify import notify_admins_reverify_summary

    summary = {"checked": 5, "ok": 3, "failed_once": 1, "demoted": 1, "errors": 0}
    notify_admins_reverify_summary(summary)
    notify_admins_reverify_summary(summary)
    row = AdminNotification.objects.get(category="apply_links")
    assert row.count == 2 and row.severity == "high"
    notify_admins_reverify_summary({"checked": 2, "ok": 2, "failed_once": 0, "demoted": 0, "errors": 0})
    assert AdminNotification.objects.count() == 1  # a clean run raises nothing


def test_visitors_never_get_source_url_in_list_or_detail():
    _job("leak-1")
    c = APIClient()
    lst = c.get("/api/v1/jobs/").json()
    assert "board.example" not in str(lst)
    det = c.get("/api/v1/jobs/leak-1/").json()
    assert "board.example" not in str(det)


def test_assisted_channel_counts_against_assisted_apply_limit():
    from apps.payments import entitlements as ent
    from apps.payments.models import Feature
    from apps.payments.tests.gating_support import exhaust, refused, seed_catalogue, switch

    seed_catalogue()
    assert Feature.objects.filter(key="assisted_apply", type="limit").exists()
    job = _job("assist-1")
    user = User.objects.create_user(email="p04-assist@example.test", password=None, role="jobseeker")
    c = APIClient()
    c.force_authenticate(user)
    # enforcement OFF: nothing refused; a metered limit is still counted so the admin sees usage (P02 consume())
    assert not refused(c.post(f"/api/v1/jobs/{job.slug}/apply/", {"channel": "assisted"}, format="json"))
    assert ent.used(ent.subject_of(user), "assisted_apply") == 1
    # enforcement ON: inside the allowance the click counts, past it the click is refused
    switch(True)
    assert not refused(c.post(f"/api/v1/jobs/{job.slug}/apply/", {"channel": "assisted"}, format="json"))
    assert ent.used(ent.subject_of(user), "assisted_apply") == 2
    exhaust(user, "assisted_apply")
    assert refused(c.post(f"/api/v1/jobs/{job.slug}/apply/", {"channel": "assisted"}, format="json"))
    # a plain external click is never gated
    assert not refused(c.post(f"/api/v1/jobs/{job.slug}/apply/", {"channel": "external"}, format="json"))


def test_release_gate_every_apply_button_job_can_apply_direct():
    """Gate: any public job that the API shows an Apply link for has can_apply_direct True."""
    _job("gate-ok")
    _job("gate-unverified", verified=False)
    _job("gate-blocked", url="https://www.indeed.com/viewjob?jk=1")
    _job("gate-nourl", url="")
    _job("gate-late", deadline=datetime.date.today() - datetime.timedelta(days=1))
    c = APIClient()
    for job in public_visible_jobs():
        d = c.get(f"/api/v1/jobs/{job.slug}/").json()
        d = d.get("data", d)
        button = bool(d.get("can_apply_direct")) and bool(d.get("direct_apply_url"))
        assert button == (job.slug == "gate-ok"), job.slug
        if d.get("direct_apply_url"):
            assert d["can_apply_direct"] is True, job.slug  # no apply URL is sent for a closed gate


def test_fresh_check_rule_is_off_by_default():
    old = _job("fresh-off", apply_url_checked_at=None)
    assert policy.require_fresh_check_hours() == 0
    assert old.can_apply_direct is True


def test_fresh_check_rule_when_on_needs_a_recent_check():
    from django.utils import timezone

    ApplyLinkSetting.objects.create(pk=1, require_fresh_check_hours=24)
    fresh = _job("fresh-ok", apply_url_checked_at=timezone.now() - datetime.timedelta(hours=2))
    stale = _job("fresh-stale", apply_url_checked_at=timezone.now() - datetime.timedelta(hours=30))
    never = _job("fresh-never", apply_url_checked_at=None)
    assert fresh.can_apply_direct is True
    assert stale.can_apply_direct is False
    assert never.can_apply_direct is False
    assert stale.public_apply_url is None


def test_admin_sets_fresh_hours_and_sees_last_reverify():
    from apps.verification.reverify import run_reverification

    c = _admin()
    r = c.put(URL, {"require_fresh_check_hours": 24, "reason": "release gate"}, format="json")
    assert r.status_code == 200, r.content
    assert policy.require_fresh_check_hours() == 24
    for bad in (-1, 1000, 1.5, True):
        assert c.put(URL, {"require_fresh_check_hours": bad, "reason": "x"}, format="json").status_code == 400
    assert c.get(URL).json()["data"]["last_reverify"] is None
    run_reverification(engine=type("E", (), {"verify_job": lambda self, j: None})())
    last = c.get(URL).json()["data"]["last_reverify"]
    assert last["summary"]["checked"] == 0 and last["at"]


def test_policy_needs_jobs_moderate_not_just_any_staff_role():
    u = User.objects.create_user(email="p04-cand@example.test", password=None, role="employer")
    c = APIClient()
    c.force_authenticate(u)
    assert c.get(URL).status_code == 403

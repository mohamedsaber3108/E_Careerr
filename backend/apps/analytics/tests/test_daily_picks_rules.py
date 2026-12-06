"""Daily picks rules (spec 08 task 3, P05 review): direct-apply only, a matched skill, explanations,
entitlement through the shared helper, per-user switch, profile_ready."""
import datetime

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.analytics import daily_picks
from apps.analytics.models import DailyPick
from apps.career.models import CareerProfile
from apps.core.models import FeatureFlag, FeatureOverride
from apps.jobs.models import Company, Job, Tag
from apps.payments import entitlements as ent
from apps.payments.models import Feature, Plan, PlanFeature, Subscription
from apps.users.models import SavedJob

User = get_user_model()
pytestmark = pytest.mark.django_db
URL = "/api/v1/analytics/daily-picks/"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _flag(key="daily_picks", on=True):
    FeatureFlag.objects.update_or_create(key=key, defaults={"label": key, "is_enabled": on})
    cache.clear()


def _job(slug, skills, quality="direct_verified", verified=True, url=None, expired=False, deadline=None):
    company = Company.objects.get_or_create(name="Acme", slug="acme")[0]
    job = Job.objects.create(
        company=company, title=f"Role {slug}", slug=slug, location="Remote", location_type="remote",
        industry="technology", experience_level="mid", description="d", source_url="https://b.example/" + slug,
        direct_apply_url=(url if url is not None else "https://acme.example/careers/" + slug) if verified else "",
        apply_url_verified=verified, posted_at=datetime.date.today(), quality_state=quality,
        is_expired=expired, deadline=deadline)
    for name in skills:
        tag, _ = Tag.objects.get_or_create(name=name, defaults={"slug": name})
        job.tags.add(tag)
    return job


@pytest.fixture
def user():
    u = User.objects.create_user(email="dpr@example.test", password="pw-12345-Ok")
    CareerProfile.objects.create(user=u, skills=["python", "django"], experience_years=4, open_to_remote=True)
    return u


def _client(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


def _slugs(resp):
    return [p["slug"] for p in resp.json()["data"]["picks"]]


def test_only_jobs_with_a_verified_open_direct_link_are_picked(user):
    _flag()
    _job("good", ["python", "django"])
    _job("unverified", ["python"], verified=False, quality="needs_verification")
    _job("expired", ["python"], expired=True)
    _job("past-deadline", ["python"], deadline=datetime.date.today() - datetime.timedelta(days=1))
    _job("stale", ["python"], quality="stale")
    _job("aggregator", ["python"], url="https://www.indeed.com/viewjob?jk=1")
    d = _client(user).get(URL).json()["data"]
    assert [p["slug"] for p in d["picks"]] == ["good"]
    assert all(p["can_apply_direct"] is True for p in d["picks"])
    assert set(DailyPick.objects.values_list("job__slug", flat=True)) == {"good"}


def test_a_job_with_no_matched_skill_is_never_picked(user):
    _flag()
    _job("match", ["python", "sql"])
    _job("nomatch", ["cobol", "fortran"])
    _job("notags", [])
    assert _slugs(_client(user).get(URL)) == ["match"]


def test_each_pick_lists_matched_and_missing_skills_and_reasons(user):
    _flag()
    _job("a", ["python", "django", "sql"])
    (p,) = _client(user).get(URL).json()["data"]["picks"]
    assert set(p["matched_skills"]) == {"python", "django"} and p["missing_skills"] == ["sql"]
    assert p["reasons"] and p["score"] >= daily_picks.MIN_SCORE and p["can_apply_direct"] is True
    assert set(p) >= {"job_id", "slug", "title", "company", "location", "day", "score", "reasons",
                      "matched_skills", "missing_skills", "can_apply_direct"}


def test_picks_are_checked_again_when_read(user):
    _flag()
    job = _job("a", ["python"])
    c = _client(user)
    assert _slugs(c.get(URL)) == ["a"]
    Job.objects.filter(pk=job.pk).update(is_expired=True)  # expired after the morning build
    assert _slugs(c.get(URL)) == []
    Job.objects.filter(pk=job.pk).update(is_expired=False, direct_apply_url="https://www.indeed.com/x")
    assert _slugs(c.get(URL)) == []


def test_profile_ready_false_without_a_profile_or_skills():
    _flag()
    bare = User.objects.create_user(email="bare@example.test", password=None)
    d = _client(bare).get(URL).json()["data"]
    assert d["profile_ready"] is False and d["picks"] == [] and d["entitled"] is True
    CareerProfile.objects.create(user=bare, skills=[])
    assert _client(User.objects.get(pk=bare.pk)).get(URL).json()["data"]["profile_ready"] is False
    CareerProfile.objects.filter(user=bare).update(skills=["python"])
    assert _client(User.objects.get(pk=bare.pk)).get(URL).json()["data"]["profile_ready"] is True  # fresh request


def test_everyone_is_entitled_while_entitlements_are_not_enforced(user):
    _flag()
    Feature.objects.create(key="daily_picks", type="bool", label_en="Daily picks")  # in the catalogue, no plan
    _job("a", ["python"])
    d = _client(user).get(URL).json()["data"]
    assert d["entitled"] is True and d["upgrade"] is None and len(d["picks"]) == 1


def test_enforced_plan_without_the_feature_gets_upgrade_options_and_no_picks(user):
    _flag()
    _flag(ent.ENFORCE_FLAG)
    feature = Feature.objects.create(key="daily_picks", type="bool", label_en="Daily picks", label_ar="ترشيحات")
    free = Plan.objects.create(slug="individual-free", name_en="Free", audience="individual", is_public=True, sort=0)
    pro = Plan.objects.create(slug="individual-pro", name_en="Pro", audience="individual", is_public=True, sort=1)
    PlanFeature.objects.create(plan=free, feature=feature, value_json=False)
    PlanFeature.objects.create(plan=pro, feature=feature, value_json=True)
    _job("a", ["python"])
    c = _client(user)
    d = c.get(URL).json()["data"]
    assert d["entitled"] is False and d["picks"] == [] and d["profile_ready"] is True
    assert d["upgrade"]["code"] == "upgrade_required" and d["upgrade"]["feature"] == "daily_picks"
    assert [o["plan"] for o in d["upgrade"]["upgrade_options"]] == ["individual-pro"]
    assert DailyPick.objects.count() == 0
    Subscription.objects.create(subject_type="user", subject_id=str(user.pk), plan=pro, status="active",
                                current_period_end=timezone.now() + datetime.timedelta(days=5))
    cache.clear()
    d = c.get(URL).json()["data"]
    assert d["entitled"] is True and len(d["picks"]) == 1


def test_route_is_closed_while_the_switch_is_off(user):
    assert _client(user).get(URL).status_code == 403
    _flag(on=False)
    assert _client(user).get(URL).status_code == 403


def test_run_daily_honours_per_user_overrides_and_the_global_switch(user):
    other = User.objects.create_user(email="dpr2@example.test", password=None)
    CareerProfile.objects.create(user=other, skills=["python"], open_to_remote=True)
    _job("a", ["python"])
    assert daily_picks.run_daily() == 0  # switch off
    _flag()
    flag = FeatureFlag.objects.get(key="daily_picks")
    FeatureOverride.objects.create(flag=flag, scope_type="user", scope_id=str(other.pk), enabled=False)
    cache.clear()
    assert daily_picks.run_daily() == 1
    assert DailyPick.objects.filter(user=user).exists() and not DailyPick.objects.filter(user=other).exists()


def test_saved_and_recent_picks_are_left_out_and_builds_are_idempotent(user):
    _flag()
    a, b = _job("a", ["python", "django"]), _job("b", ["python"])
    SavedJob.objects.create(user=user, job=a)
    first = daily_picks.build_for_user(user)
    assert [p.job.slug for p in first] == ["b"]
    assert [p.pk for p in daily_picks.build_for_user(user)] == [p.pk for p in first]
    tomorrow = timezone.localdate() + datetime.timedelta(days=1)
    assert daily_picks.build_for_user(user, tomorrow) == []  # b was picked within 14 days, a is saved


# ── who may call it ─────────────────────────────────────────────────────

def test_candidate_200_employer_403_anonymous_401_admin_allowed(user):
    _flag()
    _job("a", ["python"])
    assert _client(user).get(URL).status_code == 200
    employer = User.objects.create_user(email="dp-emp@example.test", password=None, role="employer")
    CareerProfile.objects.create(user=employer, skills=["python"])
    r = _client(employer).get(URL)
    assert r.status_code == 403 and DailyPick.objects.filter(user=employer).count() == 0
    assert APIClient().get(URL).status_code == 401
    admin = User.objects.create_user(email="dp-adm@example.test", password=None, role="admin")
    assert _client(admin).get(URL).status_code == 200
    legacy = User.objects.create_user(email="dp-legacy@example.test", password=None, role="user")
    assert _client(legacy).get(URL).status_code == 200


def test_run_daily_skips_employers_and_staff(user):
    _flag()
    _job("a", ["python"])
    for role in ("employer", "admin"):
        other = User.objects.create_user(email=f"dp-{role}@example.test", password=None, role=role)
        CareerProfile.objects.create(user=other, skills=["python"], open_to_remote=True)
    assert daily_picks.run_daily() == 1
    assert set(DailyPick.objects.values_list("user__role", flat=True)) == {"jobseeker"}

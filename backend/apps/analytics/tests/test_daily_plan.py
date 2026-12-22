"""Spec 14 E2: the daily plan. At most 3 directly applicable jobs a day, why each fits, and the CV to send."""
import datetime

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.analytics import daily_plan
from apps.analytics.models import DailyPlanItem
from apps.career.models import CareerProfile
from apps.core.models import FeatureFlag
from apps.employers.models import JobApplication
from apps.jobs.models import Company, Job, Tag
from apps.payments import entitlements as ent
from apps.payments.models import Feature, Plan, PlanFeature, Subscription
from apps.resume.models import Resume
from apps.users.models import SavedJob

User = get_user_model()
pytestmark = pytest.mark.django_db
URL = "/api/v1/analytics/daily-plan/"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _flag(key="daily_plan", on=True):
    FeatureFlag.objects.update_or_create(key=key, defaults={"label": key, "is_enabled": on})
    cache.clear()


def _job(slug, skills, quality="direct_verified", verified=True, expired=False):
    company = Company.objects.get_or_create(name="Acme", slug="acme")[0]
    job = Job.objects.create(
        company=company, title=f"Role {slug}", slug=slug, location="Remote", location_type="remote",
        industry="technology", experience_level="mid", description="d", source_url="https://b.example/" + slug,
        direct_apply_url=("https://acme.example/careers/" + slug) if verified else "",
        apply_url_verified=verified, posted_at=datetime.date.today(), quality_state=quality, is_expired=expired)
    for name in skills:
        tag, _ = Tag.objects.get_or_create(name=name, defaults={"slug": name})
        job.tags.add(tag)
    return job


def _resume(user, title, skills, **extra):
    return Resume.objects.create(user=user, title=title, skills=skills, **extra)


@pytest.fixture
def user():
    u = User.objects.create_user(email="plan@example.test", password="pw-12345-Ok")
    CareerProfile.objects.create(user=u, skills=["python", "django"], experience_years=4, open_to_remote=True)
    return u


def _client(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


def _plan(resp):
    return resp.json()["data"]["plan"]


# ---- the switch and who may call ---------------------------------------------------------------------------

def test_the_route_is_closed_while_the_switch_is_off(user):
    row = FeatureFlag.objects.get(key="daily_plan")  # the catalogue migration seeds it OFF
    assert row.is_enabled is False and row.category == "catalogue"
    assert _client(user).get(URL).status_code == 403
    FeatureFlag.objects.filter(key="daily_plan").delete()  # no row behaves the same
    cache.clear()
    assert _client(user).get(URL).status_code == 403
    assert DailyPlanItem.objects.count() == 0


def test_candidate_200_employer_403_anonymous_401(user):
    _flag()
    _job("a", ["python"])
    assert _client(user).get(URL).status_code == 200
    employer = User.objects.create_user(email="plan-emp@example.test", password=None, role="employer")
    CareerProfile.objects.create(user=employer, skills=["python"])
    assert _client(employer).get(URL).status_code == 403
    assert DailyPlanItem.objects.filter(user=employer).count() == 0
    assert APIClient().get(URL).status_code == 401


def test_a_user_without_skills_gets_an_empty_plan_and_profile_ready_false():
    _flag()
    bare = User.objects.create_user(email="plan-bare@example.test", password="pw-12345-Ok")
    _job("a", ["python"])
    d = _client(bare).get(URL).json()["data"]
    assert d["profile_ready"] is False and d["plan"] == []
    assert DailyPlanItem.objects.count() == 0


# ---- what is planned ---------------------------------------------------------------------------------------

def test_only_jobs_with_a_verified_open_direct_link_and_a_matched_skill_are_planned(user):
    _flag()
    _job("good", ["python", "django"])
    _job("unverified", ["python"], verified=False, quality="needs_verification")
    _job("expired", ["python"], expired=True)
    _job("nomatch", ["cobol"])
    plan = _plan(_client(user).get(URL))
    assert [p["slug"] for p in plan] == ["good"]
    assert plan[0]["can_apply_direct"] is True and plan[0]["position"] == 1
    assert plan[0]["reasons"] and "python" in plan[0]["matched_skills"]


def test_the_plan_has_at_most_three_lines_in_order_and_a_repeat_call_returns_the_same(user):
    _flag()
    for i in range(5):
        _job(f"j{i}", ["python", "django"])
    c = _client(user)
    first = _plan(c.get(URL))
    assert len(first) == 3 and [p["position"] for p in first] == [1, 2, 3]
    again = _plan(c.get(URL))
    assert [p["job_id"] for p in again] == [p["job_id"] for p in first]
    assert DailyPlanItem.objects.filter(user=user).count() == 3


def test_saved_applied_and_recently_planned_jobs_are_left_out(user):
    _flag()
    saved, applied, fresh = _job("saved", ["python"]), _job("applied", ["python"]), _job("fresh", ["python"])
    SavedJob.objects.create(user=user, job=saved)
    JobApplication.objects.create(user=user, job=applied)
    today = timezone.localdate()
    assert [i.job.slug for i in daily_plan.build_for_user(user, today)] == ["fresh"]
    # the next day the planned job is not offered again within 14 days
    assert daily_plan.build_for_user(user, today + datetime.timedelta(days=1)) == []
    # after 14 days it may come back
    back = daily_plan.build_for_user(user, today + datetime.timedelta(days=15))
    assert [i.job.slug for i in back] == ["fresh"]
    assert fresh.pk == back[0].job_id


def test_a_planned_job_that_stops_being_applyable_is_not_shown(user):
    _flag()
    job = _job("goes-away", ["python"])
    c = _client(user)
    assert [p["slug"] for p in _plan(c.get(URL))] == ["goes-away"]
    Job.objects.filter(pk=job.pk).update(is_expired=True)
    assert _plan(c.get(URL)) == []


def test_the_plan_picks_the_same_jobs_the_daily_picks_selection_would(user):
    from apps.analytics import daily_picks

    for i in range(4):
        _job(f"s{i}", ["python", "django"])
    best = daily_picks.select_jobs(user, daily_picks.seen_job_ids(user), 3)
    _flag()
    planned = daily_plan.build_for_user(user)
    assert [i.job_id for i in planned] == [job.pk for _s, job, _m in best]


# ---- the CV to send ----------------------------------------------------------------------------------------

def test_the_cv_that_lists_more_of_the_jobs_skills_is_suggested(user):
    _flag()
    _job("a", ["python", "django", "sql"])
    _resume(user, "General", ["excel"])
    wanted = _resume(user, "Backend", ["Python", {"name": "Django"}, "Docker"])
    cv = _plan(_client(user).get(URL))[0]["cv"]
    assert cv["id"] == str(wanted.uuid) and cv["title"] == "Backend" and cv["basis"] == "skills"
    assert {s.lower() for s in cv["skills"]} == {"python", "django"}  # shared by the CV and the job, not "docker"


def test_a_tie_goes_to_the_most_recently_edited_cv(user):
    _flag()
    _job("a", ["python"])
    old = _resume(user, "Old", ["python"])
    new = _resume(user, "New", ["python"])
    Resume.objects.filter(pk=old.pk).update(updated_at=timezone.now() - datetime.timedelta(days=30))
    assert _plan(_client(user).get(URL))[0]["cv"]["id"] == str(new.uuid)


def test_when_no_cv_lists_the_skills_the_latest_cv_is_suggested_and_says_so(user):
    _flag()
    _job("a", ["python"])
    _resume(user, "Design", ["figma"])
    latest = _resume(user, "Sales", ["negotiation"])
    cv = _plan(_client(user).get(URL))[0]["cv"]
    assert cv["id"] == str(latest.uuid) and cv["basis"] == "latest" and cv["skills"] == []


def test_inactive_cvs_are_never_suggested_and_no_cv_means_no_cv_line(user):
    _flag()
    _job("a", ["python"])
    _resume(user, "Hidden", ["python"], is_active=False)
    assert _plan(_client(user).get(URL))[0]["cv"] is None


def test_another_users_cv_is_never_suggested(user):
    _flag()
    _job("a", ["python"])
    other = User.objects.create_user(email="plan-other@example.test", password="pw-12345-Ok")
    _resume(other, "Theirs", ["python"])
    assert _plan(_client(user).get(URL))[0]["cv"] is None


def test_a_deleted_cv_leaves_the_line_without_a_cv(user):
    _flag()
    _job("a", ["python"])
    cv = _resume(user, "Backend", ["python"])
    c = _client(user)
    assert _plan(c.get(URL))[0]["cv"]["id"] == str(cv.uuid)
    cv.delete()
    line = _plan(c.get(URL))[0]
    assert line["cv"] is None and DailyPlanItem.objects.get().resume_id is None


# ---- plans and entitlement ---------------------------------------------------------------------------------

def test_everyone_is_entitled_while_entitlements_are_not_enforced(user):
    _flag()
    _job("a", ["python"])
    d = _client(user).get(URL).json()["data"]
    assert d["entitled"] is True and d["upgrade"] is None and len(d["plan"]) == 1


def test_enforced_plan_without_the_feature_gets_upgrade_options_and_no_plan(user):
    _flag()
    _flag(ent.ENFORCE_FLAG)
    feature, _ = Feature.objects.get_or_create(key="daily_plan", defaults={"type": "bool", "label_en": "Daily plan"})
    free = Plan.objects.create(slug="individual-free", name_en="Free", audience="individual", is_public=True, sort=0)
    pro = Plan.objects.create(slug="individual-pro", name_en="Pro", audience="individual", is_public=True, sort=1)
    PlanFeature.objects.create(plan=free, feature=feature, value_json=False)
    PlanFeature.objects.create(plan=pro, feature=feature, value_json=True)
    _job("a", ["python"])
    c = _client(user)
    d = c.get(URL).json()["data"]
    assert d["entitled"] is False and d["plan"] == [] and d["profile_ready"] is True
    assert d["upgrade"]["code"] == "upgrade_required" and d["upgrade"]["feature"] == "daily_plan"
    assert DailyPlanItem.objects.count() == 0
    Subscription.objects.create(subject_type="user", subject_id=str(user.pk), plan=pro, status="active",
                                current_period_end=timezone.now() + datetime.timedelta(days=5))
    cache.clear()
    d = c.get(URL).json()["data"]
    assert d["entitled"] is True and len(d["plan"]) == 1


# ---- the plan never applies for the user -------------------------------------------------------------------

def test_building_a_plan_creates_no_application_and_no_save(user):
    _flag()
    _job("a", ["python"])
    _resume(user, "Backend", ["python"])
    _client(user).get(URL)
    assert JobApplication.objects.count() == 0 and SavedJob.objects.count() == 0


def test_the_users_data_export_and_erasure_cover_the_plan(user):
    from apps.accounts import gdpr_data

    assert any(c.model == "analytics.DailyPlanItem" for c in gdpr_data.CATEGORIES)

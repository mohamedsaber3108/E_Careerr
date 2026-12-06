"""Daily picks: switch, entitlement, direct-apply-only picks with matched skills, no applied jobs."""
import datetime

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.career.models import CareerProfile
from apps.core.models import FeatureFlag
from apps.employers.models import JobApplication
from apps.jobs.models import Company, Job, Tag
from apps.payments import entitlements as ent
from apps.payments.models import Feature, Plan, PlanFeature

pytestmark = pytest.mark.django_db
URL = "/api/v1/search/daily-picks/"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _flag(key, on):
    FeatureFlag.objects.update_or_create(key=key, defaults={"label": key, "is_enabled": on})
    cache.clear()


def _job(slug, skills, **kw):
    company = Company.objects.create(name=f"Co {slug}", slug=f"co-{slug}")
    data = dict(
        company=company, title="Backend Engineer " + slug, slug=slug, location="Remote", location_type="remote",
        industry="technology", experience_level="mid", description="d", source_url="https://board.example/" + slug,
        direct_apply_url="https://acme.example/careers/" + slug, apply_url_verified=True,
        posted_at=datetime.date.today(), quality_state="direct_verified",
    )
    data.update(kw)
    job = Job.objects.create(**data)
    for name in skills:
        tag, _ = Tag.objects.get_or_create(name=name, defaults={"slug": name})
        job.tags.add(tag)
    return job


@pytest.fixture
def user():
    u = get_user_model().objects.create_user(email="dp@example.com", password="pw-12345-Ok")
    CareerProfile.objects.create(user=u, skills=["python", "django"], experience_years=4, open_to_remote=True)
    return u


def _get(user):
    c = APIClient()
    c.force_authenticate(user)
    body = c.get(URL).json()
    return body.get("data", body)


def test_needs_sign_in():
    assert APIClient().get(URL).status_code in (401, 403)


def test_hidden_when_the_switch_is_off_or_missing(user):
    _job("p-off", ["python"])
    data = _get(user)
    assert data["enabled"] is False and data["picks"] == []
    _flag("daily_picks", False)
    assert _get(user)["enabled"] is False


def test_picks_only_verified_direct_apply_jobs_with_matched_skills(user):
    _flag("daily_picks", True)
    _job("p-good", ["python", "django"])
    _job("p-unverified", ["python"], apply_url_verified=False)
    _job("p-nourl", ["python"], direct_apply_url="")
    _job("p-rejected", ["python"], quality_state="rejected")
    _job("p-nomatch", ["cobol"])
    data = _get(user)
    assert data["enabled"] is True and data["entitled"] is True
    assert [p["slug"] for p in data["picks"]] == ["p-good"]
    pick = data["picks"][0]
    assert sorted(pick["matched_skills"]) == ["django", "python"]
    assert pick["can_apply_direct"] is True
    assert pick["match_score"] >= 40 and pick["pick_reason"]


def test_skips_jobs_already_applied_to(user):
    _flag("daily_picks", True)
    job = _job("p-applied", ["python"])
    _job("p-fresh", ["python"])
    JobApplication.objects.create(user=user, job=job)
    assert [p["slug"] for p in _get(user)["picks"]] == ["p-fresh"]


def test_best_five_by_score(user):
    _flag("daily_picks", True)
    for i in range(7):
        _job(f"p-many-{i}", ["python"])
    assert len(_get(user)["picks"]) == 5


def test_not_ready_without_a_profile():
    u = get_user_model().objects.create_user(email="np@example.com", password="pw-12345-Ok")
    _flag("daily_picks", True)
    data = _get(u)
    assert data["enabled"] is True and data["profile_ready"] is False and data["picks"] == []


def _plans():
    feature = Feature.objects.create(key="daily_picks", type="bool", audience="individual", label_en="Daily picks")
    free = Plan.objects.create(slug="individual-free", name_en="Free", audience="individual", is_public=True, sort=0)
    pro = Plan.objects.create(slug="individual-pro", name_en="Pro", audience="individual", is_public=True, sort=1)
    PlanFeature.objects.create(plan=free, feature=feature, value_json=False)
    PlanFeature.objects.create(plan=pro, feature=feature, value_json=True)
    return free, pro


def test_plan_without_the_feature_gets_an_upgrade_note_only_when_enforced(user):
    _flag("daily_picks", True)
    _plans()
    _job("p-ent", ["python"])
    # entitlements_enforced is OFF: nobody is refused, like every other gated feature
    off = _get(user)
    assert off["entitled"] is True and len(off["picks"]) == 1
    _flag(ent.ENFORCE_FLAG, True)
    on = _get(user)
    assert on["enabled"] is True and on["entitled"] is False and on["picks"] == []
    assert on["upgrade"]["message"]
    assert isinstance(on["upgrade"]["options"], list)

"""Spec 14 E4: the company insight card. Real counts only; the response rate hides until the sample is big enough."""
import datetime

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag
from apps.jobs import company_insight
from apps.jobs.models import Company, Job, TrackerCard

pytestmark = pytest.mark.django_db
User = get_user_model()
TODAY = datetime.date(2026, 12, 22)
NOW = datetime.datetime(2026, 12, 20, tzinfo=datetime.timezone.utc)


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


@pytest.fixture
def company():
    return Company.objects.create(name="Acme", slug="acme-ins", industry="technology", is_active=True)


def _job(company, slug, days_ago=5, direct=True, state="direct_verified", expired=False):
    return Job.objects.create(
        company=company, title=f"Role {slug}", slug=slug, location="Remote", location_type="remote",
        industry="technology", experience_level="mid", description="d", source_url=f"https://b.example/{slug}",
        direct_apply_url=f"https://acme.example/careers/{slug}" if direct else "", apply_url_verified=direct,
        posted_at=TODAY - datetime.timedelta(days=days_ago), quality_state=state, is_expired=expired)


def _people(n):
    return [User.objects.create_user(email=f"ins{i}@example.test", password="pw-12345-Ok") for i in range(n)]


def _apply(user, job, stage="applied", **kw):
    return TrackerCard.objects.create(user=user, job=job, stage=stage, applied_at=NOW, **kw)


# ---- hiring velocity --------------------------------------------------------------------------------------------

def test_velocity_counts_the_last_30_days_against_the_30_before(company):
    for i in range(3):
        _job(company, f"new{i}", days_ago=3 + i)
    for i in range(2):
        _job(company, f"old{i}", days_ago=40 + i)
    _job(company, "ancient", days_ago=90)
    v = company_insight.build(company, TODAY)["velocity"]
    assert (v["posted_recent"], v["posted_before"], v["trend"]) == (3, 2, "up")


def test_velocity_trend_down_same_and_none(company):
    _job(company, "r1", days_ago=3)
    for i in range(2):
        _job(company, f"b{i}", days_ago=40 + i)
    assert company_insight.build(company, TODAY)["velocity"]["trend"] == "down"
    Job.objects.filter(slug__startswith="b").delete()
    _job(company, "b-same", days_ago=45)
    assert company_insight.build(company, TODAY)["velocity"]["trend"] == "same"
    empty = Company.objects.create(name="Empty", slug="empty-ins", is_active=True)
    assert company_insight.build(empty, TODAY)["velocity"] == {
        "window_days": 30, "posted_recent": 0, "posted_before": 0, "trend": None}


def test_only_publicly_visible_jobs_count(company):
    _job(company, "ok", days_ago=2)
    _job(company, "gone", days_ago=2, expired=True)
    _job(company, "hidden", days_ago=2, state="rejected")
    assert company_insight.build(company, TODAY)["velocity"]["posted_recent"] == 1


# ---- verified direct-apply share --------------------------------------------------------------------------------

def test_direct_apply_share_is_the_platform_rule_not_a_guess(company):
    _job(company, "d1")
    _job(company, "d2")
    _job(company, "no-link", direct=False, state="needs_verification")
    s = company_insight.build(company, TODAY)["direct_apply"]
    assert (s["open_jobs"], s["direct_jobs"], s["share"]) == (3, 2, 67)


def test_no_open_jobs_means_no_share(company):
    assert company_insight.build(company, TODAY)["direct_apply"] == {"open_jobs": 0, "direct_jobs": 0, "share": None}


# ---- response rate from our users -------------------------------------------------------------------------------

def test_the_response_rate_stays_hidden_below_the_minimum_sample(company):
    job = _job(company, "j")
    people = _people(4)  # four people, ten applications: still too few people
    for i in range(10):
        _apply(people[i % 4], _job(company, f"x{i}"), stage="interview" if i < 5 else "applied")
    r = company_insight.build(company, TODAY)["response"]
    assert r["enough_data"] is False and r["rate"] is None and r["applications"] is None and r["responses"] is None
    assert job is not None


def test_the_response_rate_needs_enough_applications_as_well_as_enough_people(company):
    people = _people(5)
    for i in range(5):  # five people, five applications: too few applications
        _apply(people[i], _job(company, f"y{i}"))
    assert company_insight.build(company, TODAY)["response"]["rate"] is None


def test_the_response_rate_shows_once_the_sample_is_large_enough(company):
    people = _people(5)
    for i in range(10):
        _apply(people[i % 5], _job(company, f"z{i}"), stage="interview" if i < 3 else "applied")
    r = company_insight.build(company, TODAY)["response"]
    assert r["enough_data"] is True
    assert (r["applications"], r["responses"], r["rate"]) == (10, 3, 30)


def test_saved_opened_and_never_applied_closed_cards_are_not_counted(company):
    people = _people(5)
    for i in range(10):
        _apply(people[i % 5], _job(company, f"w{i}"))
    TrackerCard.objects.create(user=people[0], job=_job(company, "s"), stage="saved")
    TrackerCard.objects.create(user=people[1], job=_job(company, "o"), stage="opened")
    TrackerCard.objects.create(user=people[2], job=_job(company, "c"), stage="closed")
    assert company_insight.build(company, TODAY)["response"]["applications"] == 10


def test_another_companys_applications_are_not_counted(company):
    other = Company.objects.create(name="Other", slug="other-ins", is_active=True)
    people = _people(5)
    for i in range(10):
        _apply(people[i % 5], _job(other, f"q{i}"))
    assert company_insight.build(company, TODAY)["response"]["applications"] is None


def test_the_answer_never_carries_who_applied(company):
    people = _people(5)
    for i in range(10):
        _apply(people[i % 5], _job(company, f"p{i}"))
    text = str(company_insight.build(company, TODAY))
    assert not any(p.email in text for p in people)
    assert not any(k in text for k in ("user_id", "email", "applicant"))


# ---- the route --------------------------------------------------------------------------------------------------

URL = "/api/v1/jobs/companies/acme-ins/insight/"


def test_the_route_is_closed_while_the_switch_is_off(company):
    row = FeatureFlag.objects.get(key="company_insight")
    assert row.is_enabled is False and row.category == "catalogue"
    r = APIClient().get(URL)
    assert r.status_code == 403 and r.json()["errors"]["code"] == "feature_disabled"
    FeatureFlag.objects.filter(key="company_insight").delete()  # no row behaves the same
    cache.clear()
    assert APIClient().get(URL).status_code == 403


def test_the_route_answers_a_visitor_once_the_switch_is_on_and_404s_an_unknown_company(company):
    FeatureFlag.objects.update_or_create(key="company_insight", defaults={"label": "x", "is_enabled": True})
    cache.clear()
    _job(company, "r1", days_ago=1)
    r = APIClient().get(URL)
    assert r.status_code == 200
    data = r.json()["data"]
    assert set(data) == {"velocity", "direct_apply", "response"}
    assert APIClient().get("/api/v1/jobs/companies/no-such/insight/").status_code == 404

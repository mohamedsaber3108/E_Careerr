"""FT-18: the monthly self-development report. Career data only, behind a switch that starts OFF."""
import datetime
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.template.loader import render_to_string
from django.utils import timezone
from rest_framework.test import APIClient

from apps.analytics import monthly_report
from apps.analytics.models import MonthlyReport
from apps.career.models import CareerProfile, CareerUserSkill, TalentScore
from apps.core.models import FeatureFlag
from apps.jobs.models import Company, Job, TrackerCard
from apps.payments import entitlements as ent
from apps.payments.models import Feature, Plan, PlanFeature
from apps.skills.models import Skill

User = get_user_model()
pytestmark = pytest.mark.django_db
URL = "/api/v1/analytics/monthly-report/"
TODAY = datetime.date(2026, 12, 10)  # the report is for November 2026
NOV = datetime.datetime(2026, 11, 15, 12, 0, tzinfo=datetime.timezone.utc)
OCT = datetime.datetime(2026, 10, 15, 12, 0, tzinfo=datetime.timezone.utc)


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _flag(key="monthly_report", on=True):
    FeatureFlag.objects.update_or_create(key=key, defaults={"label": key, "is_enabled": on})
    cache.clear()


@pytest.fixture
def user():
    u = User.objects.create_user(email="month@example.test", password="pw-12345-Ok")
    CareerProfile.objects.create(user=u, skills=["python"], experience_years=2)
    return u


def _client(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


def _job(slug):
    company = Company.objects.get_or_create(name="Acme", slug="acme")[0]
    return Job.objects.create(company=company, title=f"Role {slug}", slug=slug, location="Remote",
                              location_type="remote", industry="technology", experience_level="mid",
                              description="d", source_url="https://b.example/" + slug,
                              posted_at=datetime.date.today())


def _card(user, slug, stage, when=NOV):
    card = TrackerCard.objects.create(user=user, job=_job(slug), stage=stage)
    TrackerCard.objects.filter(pk=card.pk).update(stage_changed_at=when)
    return card


def _skill(user, name, when=NOV, verified=False):
    skill = Skill.objects.create(name=name, esco_uri=f"http://data.europa.eu/esco/skill/{name.lower()}")
    row = CareerUserSkill.objects.create(user=user, skill=skill, verified=verified)
    CareerUserSkill.objects.filter(pk=row.pk).update(created_at=when)
    return row


def _score(user, **dims):
    values = {"overall_score": 0.5, "skill_score": 0.6, "experience_score": 0.5, "education_score": 0.4,
              "portfolio_score": 0.2, "growth_score": 0.7, "communication_score": 0.9, "interview_score": 0.0}
    values.update(dims)
    return TalentScore.objects.update_or_create(user=user, defaults=values)[0]


# ---- the switch and who may call ---------------------------------------------------------------------------

def test_the_route_is_closed_while_the_switch_is_off(user):
    row = FeatureFlag.objects.get(key="monthly_report")  # the catalogue migration seeds it OFF
    assert row.is_enabled is False and row.category == "catalogue"
    assert _client(user).get(URL).status_code == 403
    FeatureFlag.objects.filter(key="monthly_report").delete()  # no row behaves the same
    cache.clear()
    assert _client(user).get(URL).status_code == 403
    assert MonthlyReport.objects.count() == 0


def test_the_email_switch_is_seeded_off():
    row = FeatureFlag.objects.get(key="monthly_report_email")
    assert row.is_enabled is False and row.category == "emails"


def test_candidate_200_employer_403_anonymous_401(user):
    _flag()
    _skill(user, "Python")
    assert _client(user).get(URL).status_code == 200
    employer = User.objects.create_user(email="month-emp@example.test", password=None, role="employer")
    assert _client(employer).get(URL).status_code == 403
    assert APIClient().get(URL).status_code == 401


# ---- the period and the numbers -----------------------------------------------------------------------------

def test_the_period_is_the_last_full_calendar_month():
    assert monthly_report.period_for(datetime.date(2026, 12, 10)) == (datetime.date(2026, 11, 1), datetime.date(2026, 11, 30))
    assert monthly_report.period_for(datetime.date(2027, 1, 1)) == (datetime.date(2026, 12, 1), datetime.date(2026, 12, 31))
    assert monthly_report.period_for(datetime.date(2026, 3, 31)) == (datetime.date(2026, 2, 1), datetime.date(2026, 2, 28))


def test_board_cards_are_counted_by_the_stage_they_moved_into_during_the_month(user):
    _card(user, "a", "saved")
    _card(user, "b", "applied")
    _card(user, "c", "applied")
    _card(user, "d", "interview")
    _card(user, "e", "applied", when=OCT)  # moved in October: not November's
    data = monthly_report.get_or_build(user, TODAY).data
    assert data["applications"] == {"saved": 1, "opened": 0, "applied": 2, "interview": 1, "offer": 0, "on_board": 5}


def test_another_users_cards_and_skills_are_never_counted(user):
    other = User.objects.create_user(email="other@example.test", password="pw-12345-Ok")
    _card(other, "x", "applied")
    _skill(other, "Rust")
    _skill(user, "Python")
    data = monthly_report.get_or_build(user, TODAY).data
    assert data["applications"]["applied"] == 0 and data["skills"]["total"] == 1


def test_skills_total_added_verified_and_names(user):
    _skill(user, "Python", when=NOV, verified=True)
    _skill(user, "Django", when=NOV)
    _skill(user, "SQL", when=OCT)
    s = monthly_report.get_or_build(user, TODAY).data["skills"]
    assert (s["total"], s["added"], s["verified"]) == (3, 2, 1)
    assert sorted(s["added_names"]) == ["Django", "Python"]
    assert s["previous_total"] is None


# ---- the talent score ----------------------------------------------------------------------------------------

def test_no_score_section_when_the_score_was_never_calculated(user):
    _skill(user, "Python")
    assert monthly_report.get_or_build(user, TODAY).data["score"] is None
    _score(user, skill_score=0, experience_score=0, education_score=0, portfolio_score=0, growth_score=0,
           communication_score=0, overall_score=0)
    MonthlyReport.objects.all().delete()
    assert monthly_report.get_or_build(user, TODAY).data["score"] is None


def test_the_practice_dimension_is_never_the_strongest_or_the_weakest(user):
    _skill(user, "Python")
    _score(user, interview_score=0.0)  # lowest of all, but it belongs to the practice pages
    score = monthly_report.get_or_build(user, TODAY).data["score"]
    assert "interview_score" not in score["dimensions"]
    assert score["weakest"] == "portfolio_score" and score["strongest"] == "communication_score"
    assert score["overall"] == 50 and score["change"] is None and score["previous"] is None


def test_the_change_comes_from_last_months_saved_report(user):
    _skill(user, "Python")
    _score(user, overall_score=0.40)
    monthly_report.get_or_build(user, datetime.date(2026, 11, 10))  # October's report
    _score(user, overall_score=0.55)
    report = monthly_report.get_or_build(user, TODAY)
    assert report.data["score"]["previous"] == 40 and report.data["score"]["overall"] == 55
    assert report.data["score"]["change"] == 15
    assert report.data["skills"]["previous_total"] == 1


# ---- built once, and nothing to report -----------------------------------------------------------------------

def test_a_report_is_built_once_per_month(user):
    _skill(user, "Python")
    first = monthly_report.get_or_build(user, TODAY)
    _card(user, "late", "applied")  # after the first build: the saved report does not change
    again = monthly_report.get_or_build(user, datetime.date(2026, 12, 20))
    assert again.pk == first.pk and again.data == first.data
    assert MonthlyReport.objects.filter(user=user).count() == 1


def test_a_user_with_nothing_yet_gets_no_report_and_the_api_says_so(user):
    _flag()
    assert monthly_report.get_or_build(user, TODAY) is None
    d = _client(user).get(URL).json()["data"]
    assert d["report"] is None and d["entitled"] is True
    assert MonthlyReport.objects.count() == 0


def test_the_api_answers_with_the_report(user):
    _flag()
    _skill(user, "Python")
    _card(user, "a", "applied")
    _score(user)
    d = _client(user).get(URL).json()["data"]["report"]
    assert d["period_start"] and d["period_end"]
    assert d["applications"]["applied"] >= 0 and d["skills"]["total"] == 1
    assert d["score"]["weakest"] == "portfolio_score"
    assert {"key", "link"} <= set(d["next_steps"][0])


# ---- next steps are rules, and never point at the practice pages ---------------------------------------------

def test_next_steps_are_at_most_three_and_never_link_to_a_practice_page(user):
    _skill(user, "Python", when=OCT)
    for weak in ("skill_score", "experience_score", "education_score", "portfolio_score", "growth_score",
                 "communication_score"):
        dims = {d: 0.9 for d in monthly_report.DIMENSIONS}
        dims[weak] = 0.01
        _score(user, **dims)
        MonthlyReport.objects.all().delete()
        steps = monthly_report.get_or_build(user, TODAY).data["next_steps"]
        assert 1 <= len(steps) <= 3
        for step in steps:
            assert step["key"] in monthly_report.STEP_TEXT
            assert not step["link"].startswith(("/app/interviews", "/app/coding-practice", "/app/assessments"))


def test_a_user_who_applied_is_not_told_to_start_applying(user):
    _card(user, "a", "applied")
    _skill(user, "Python")
    keys = [s["key"] for s in monthly_report.get_or_build(user, TODAY).data["next_steps"]]
    assert "start_applying" not in keys


# ---- who may see it: the plan ---------------------------------------------------------------------------------

def test_enforced_plan_without_the_feature_gets_upgrade_options_and_no_report(user):
    _flag()
    _flag(ent.ENFORCE_FLAG)
    feature, _ = Feature.objects.get_or_create(key="monthly_report", defaults={"type": "bool", "label_en": "Monthly report"})
    free = Plan.objects.create(slug="individual-free", name_en="Free", audience="individual", is_public=True, sort=0)
    PlanFeature.objects.create(plan=free, feature=feature, value_json=False)
    _skill(user, "Python")
    d = _client(user).get(URL).json()["data"]
    assert d["entitled"] is False and d["report"] is None
    assert d["upgrade"]["code"] == "upgrade_required" and d["upgrade"]["feature"] == "monthly_report"
    assert MonthlyReport.objects.count() == 0


def test_the_users_data_export_and_erasure_cover_the_report():
    from apps.accounts import gdpr_data

    assert any(c.model == "analytics.MonthlyReport" for c in gdpr_data.CATEGORIES)


# ---- the email --------------------------------------------------------------------------------------------------

def test_the_email_template_row_and_page_exist_and_the_type_is_marketing():
    from apps.emails import policy
    from apps.emails.models import EmailTemplate

    row = EmailTemplate.objects.get(template_type="monthly_career_report")
    assert row.is_active and "monthly_career_report.html" in row.html_body
    assert "monthly_career_report" in policy.MARKETING_TYPES


def test_the_email_has_arabic_and_english_and_no_practice_link(user):
    _skill(user, "Python")
    _score(user)
    html = render_to_string("monthly_career_report.html", monthly_report.email_context(
        user, monthly_report.get_or_build(user, TODAY).data))
    assert "تقريرك المهني الشهري" in html and "Your monthly career report" in html
    for page in ("/app/interviews", "/app/coding-practice", "/app/assessments"):
        assert page not in html


def _eligible_user(email="mail@example.test"):
    u = User.objects.create_user(email=email, password="pw-12345-Ok")
    CareerProfile.objects.create(user=u, skills=["python"])
    return u


def test_the_monthly_task_sends_nothing_while_a_switch_is_off(user):
    from apps.emails import tasks

    _skill(user, "Python")
    with mock.patch.object(tasks.email_service, "send_template_email", return_value=(True, "t")) as send:
        assert tasks.send_monthly_career_report() == 0  # both off
        _flag()
        assert tasks.send_monthly_career_report() == 0  # report on, email off
        _flag(on=False)
        _flag("monthly_report_email")
        assert tasks.send_monthly_career_report() == 0  # email on, report off
    send.assert_not_called()


def test_the_monthly_task_sends_once_to_an_eligible_user_and_never_twice(user):
    from apps.emails import tasks

    _flag()
    _flag("monthly_report_email")
    _skill(user, "Python")
    start, end = monthly_report.period_for()
    with mock.patch.object(tasks.email_service, "send_template_email", return_value=(True, "t")) as send, \
         mock.patch("apps.legal.services.can_send_marketing", return_value=True):
        # the skill was added "now", so the current month's report may have no November rows; it still has skills
        assert tasks.send_monthly_career_report() == 1
        assert tasks.send_monthly_career_report() == 0  # emailed_at is set: no second email
    assert send.call_count == 1 and send.call_args.kwargs["template_type"] == "monthly_career_report"
    assert MonthlyReport.objects.get(user=user, period_end=end).emailed_at is not None


def test_the_monthly_task_skips_a_user_without_marketing_consent(user):
    from apps.emails import tasks

    _flag()
    _flag("monthly_report_email")
    _skill(user, "Python")
    with mock.patch.object(tasks.email_service, "send_template_email", return_value=(True, "t")) as send, \
         mock.patch("apps.legal.services.can_send_marketing", return_value=False):
        assert tasks.send_monthly_career_report() == 0
    send.assert_not_called()
    assert MonthlyReport.objects.count() == 0


def test_the_test_command_refuses_a_job_seeker_and_sends_one_message_to_staff(user):
    from apps.emails import management  # noqa: F401  (the command package)
    from apps.emails.service import email_service

    with pytest.raises(CommandError):
        call_command("send_test_monthly_report", "--to", user.email)
    staff = User.objects.create_user(email="owner@example.test", password="pw-12345-Ok", is_staff=True)
    with mock.patch("apps.emails.policy.blocked_reason", return_value=None), \
         mock.patch.object(email_service, "send_template_email", return_value=(True, "trk")) as send:
        call_command("send_test_monthly_report", "--to", staff.email)
    assert send.call_count == 1 and send.call_args.kwargs["user"] == staff
    assert MonthlyReport.objects.count() == 0  # a test never counts as the month's report


def test_the_beat_schedule_runs_the_task_on_the_first_of_the_month():
    from config.celery import app

    entry = app.conf.beat_schedule["send-monthly-career-report"]
    assert entry["task"] == "apps.emails.tasks.send_monthly_career_report"
    assert str(entry["schedule"].day_of_month) == "{1}"

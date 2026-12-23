"""Spec 14 E3: outcome learning. Which CV went with an application, how the job was found, and the candidate's own
response rate by each. Only the candidate's own board is read; a rate needs MIN_SAMPLE applications behind it."""
import datetime

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.analytics.models import DailyPick, DailyPlanItem
from apps.jobs import tracker
from apps.jobs.models import Company, Job, TrackerCard
from apps.resume.models import Resume

pytestmark = pytest.mark.django_db
User = get_user_model()
BOARD = "/api/v1/jobs/tracker/"
OUTCOMES = "/api/v1/jobs/tracker/outcomes/"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _job(slug):
    company = Company.objects.get_or_create(name="Acme", slug="acme-out")[0]
    return Job.objects.create(
        company=company, title=f"Role {slug}", slug=slug, location="Remote", location_type="remote",
        industry="technology", experience_level="mid", description="d", source_url=f"https://b.example/{slug}",
        posted_at=datetime.date.today(), quality_state="direct_verified")


@pytest.fixture
def user():
    return User.objects.create_user(email="out@example.test", password="pw-12345-Ok")


def _client(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


def _card(user, slug, stage, **kw):
    return TrackerCard.objects.create(user=user, job=_job(slug), stage=stage, **kw)


# ---- recording the CV and the source ---------------------------------------------------------------------------

def test_a_card_can_record_the_cv_and_the_source_and_the_cv_title_is_kept(user):
    cv = Resume.objects.create(user=user, title="Backend CV")
    card = _card(user, "a", "opened")
    r = _client(user).patch(f"{BOARD}{card.pk}/", {"resume": str(cv.uuid), "source": "search"}, format="json")
    assert r.status_code == 200, r.content
    data = r.json()["data"]
    assert data["resume"] == str(cv.uuid) and data["cv_label"] == "Backend CV" and data["source"] == "search"
    Resume.objects.filter(pk=cv.pk).update(title="Renamed")
    cv.delete()  # the CV is deleted later: the card keeps what it was called
    card.refresh_from_db()
    assert card.resume_id is None and card.cv_label == "Backend CV"


def test_the_cv_and_the_source_can_be_cleared(user):
    cv = Resume.objects.create(user=user, title="Backend CV")
    card = _card(user, "a", "opened", resume=cv, cv_label="Backend CV", source="search")
    r = _client(user).patch(f"{BOARD}{card.pk}/", {"resume": None, "source": ""}, format="json")
    assert r.status_code == 200
    card.refresh_from_db()
    assert card.resume_id is None and card.cv_label == "" and card.source == ""


def test_another_persons_cv_is_refused_as_not_found_and_nothing_changes(user):
    other = User.objects.create_user(email="other-out@example.test", password="pw-12345-Ok")
    theirs = Resume.objects.create(user=other, title="Theirs")
    card = _card(user, "a", "opened")
    r = _client(user).patch(f"{BOARD}{card.pk}/", {"resume": str(theirs.uuid), "source": "search"}, format="json")
    assert r.status_code == 404
    card.refresh_from_db()
    assert card.resume_id is None and card.source == ""


def test_an_unknown_source_is_refused(user):
    card = _card(user, "a", "opened")
    assert _client(user).patch(f"{BOARD}{card.pk}/", {"source": "telepathy"}, format="json").status_code == 400


def test_the_stage_timestamps_are_set_once(user):
    card = _card(user, "a", "opened")
    c = _client(user)
    c.patch(f"{BOARD}{card.pk}/", {"stage": "applied"}, format="json")
    card.refresh_from_db()
    first_applied = card.applied_at
    assert first_applied is not None and card.responded_at is None
    c.patch(f"{BOARD}{card.pk}/", {"stage": "interview"}, format="json")
    card.refresh_from_db()
    assert card.applied_at == first_applied and card.responded_at is not None
    first_response = card.responded_at
    c.patch(f"{BOARD}{card.pk}/", {"stage": "offer"}, format="json")
    card.refresh_from_db()
    assert card.responded_at == first_response


def test_new_cards_take_the_source_and_cv_from_the_candidates_own_plan_and_picks(user):
    cv = Resume.objects.create(user=user, title="Plan CV")
    planned, picked, plain = _job("planned"), _job("picked"), _job("plain")
    DailyPlanItem.objects.create(user=user, day=datetime.date.today(), position=1, job=planned, resume=cv,
                                 cv_basis="skills", cv_skills=["python"])
    DailyPick.objects.create(user=user, day=datetime.date.today(), job=picked)
    from apps.users.models import SavedJob

    for job in (planned, picked, plain):
        SavedJob.objects.create(user=user, job=job)
    cards = {c.job.slug: c for c in tracker.board(user)}
    assert (cards["planned"].source, cards["planned"].resume_id, cards["planned"].cv_label) == ("daily_plan", cv.pk, "Plan CV")
    assert (cards["picked"].source, cards["picked"].resume_id) == ("daily_picks", None)
    assert (cards["plain"].source, cards["plain"].resume_id) == ("", None)


# ---- the numbers ------------------------------------------------------------------------------------------------

def _many(user, n_applied, n_response, cv=None, source="search", prefix="x"):
    for i in range(n_applied):
        stage = "interview" if i < n_response else "applied"
        _card(user, f"{prefix}-{i}", stage, resume=cv, cv_label=cv.title if cv else "", source=source,
              applied_at=datetime.datetime.now(datetime.timezone.utc))


def test_a_rate_needs_the_minimum_number_of_applications(user):
    _many(user, 4, 2, prefix="a")
    out = tracker.outcomes(user)
    assert out["total"] == {"applied": 4, "responses": 2, "rate": None} and out["min_sample"] == 5
    _many(user, 1, 0, prefix="b")
    out = tracker.outcomes(user)
    assert out["total"] == {"applied": 5, "responses": 2, "rate": 40}


def test_the_rate_is_grouped_by_cv_and_by_source(user):
    backend = Resume.objects.create(user=user, title="Backend CV")
    general = Resume.objects.create(user=user, title="General CV")
    _many(user, 6, 3, cv=backend, source="daily_plan", prefix="b")
    _many(user, 2, 0, cv=general, source="search", prefix="g")
    _many(user, 1, 1, cv=None, source="", prefix="n")
    out = tracker.outcomes(user)
    by_cv = {r["label"]: r for r in out["by_cv"]}
    assert (by_cv["Backend CV"]["applied"], by_cv["Backend CV"]["responses"], by_cv["Backend CV"]["rate"]) == (6, 3, 50)
    assert by_cv["General CV"]["rate"] is None  # only 2 applications
    assert by_cv[""]["applied"] == 1  # an application with no CV recorded is counted, under "not recorded"
    by_source = {r["key"]: r for r in out["by_source"]}
    assert by_source["daily_plan"]["rate"] == 50 and by_source["search"]["rate"] is None and by_source[""]["applied"] == 1
    assert out["by_cv"][0]["label"] == "Backend CV"  # the biggest group first


def test_saved_and_opened_cards_and_unapplied_closed_cards_are_not_applications(user):
    _card(user, "s", "saved")
    _card(user, "o", "opened")
    _card(user, "c-never", "closed")  # closed without ever applying
    _card(user, "c-applied", "closed", applied_at=datetime.datetime.now(datetime.timezone.utc))  # applied, then rejected
    out = tracker.outcomes(user)
    assert out["total"]["applied"] == 1 and out["total"]["responses"] == 0


def test_a_card_closed_after_an_interview_still_counts_as_a_response(user):
    now = datetime.datetime.now(datetime.timezone.utc)
    _card(user, "ci", "closed", applied_at=now, responded_at=now)
    assert tracker.outcomes(user)["total"] == {"applied": 1, "responses": 1, "rate": None}


def test_only_the_candidates_own_board_is_read(user):
    other = User.objects.create_user(email="other-out2@example.test", password="pw-12345-Ok")
    _many(other, 8, 8, prefix="o")
    assert tracker.outcomes(user)["total"]["applied"] == 0


def test_a_card_that_proves_applied_by_its_stage_counts_without_a_timestamp(user):
    _card(user, "legacy", "interview")  # a card from before the timestamps existed
    assert tracker.outcomes(user)["total"] == {"applied": 1, "responses": 1, "rate": None}


# ---- the route --------------------------------------------------------------------------------------------------

def test_the_outcomes_route_answers_the_signed_in_user_only(user):
    _many(user, 5, 1, prefix="r")
    r = _client(user).get(OUTCOMES)
    assert r.status_code == 200
    assert r.json()["data"]["total"] == {"applied": 5, "responses": 1, "rate": 20}
    assert APIClient().get(OUTCOMES).status_code == 401


def test_the_tracker_kill_switch_also_closes_the_outcomes(user):
    from apps.core.models import FeatureFlag

    FeatureFlag.objects.update_or_create(key="applications_tracker", defaults={"label": "t", "is_enabled": False})
    cache.clear()
    r = _client(user).get(OUTCOMES)
    assert r.status_code == 403 and r.json()["errors"]["code"] == "feature_disabled"

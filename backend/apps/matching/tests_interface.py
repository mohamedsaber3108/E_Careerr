"""Decision 0011 / spec 14 T10: one matching interface, and the old call sites go through it."""
from datetime import timedelta
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.career.models import CareerProfile
from apps.jobs.models import Company, Job
from apps.matching import interface
from apps.matching.engine import unified_matching_engine

pytestmark = pytest.mark.django_db
User = get_user_model()


def _job(company, title, location="Cairo, Egypt", days_ago=0, **kw):
    from apps.jobs.models import Tag

    tags = kw.pop("tags", [])
    posted = kw.pop("posted_at", timezone.localdate() - timedelta(days=days_ago))
    job = Job.objects.create(
        company=company, title=title, slug=f"{title.lower().replace(' ', '-')}-{company.pk}-{days_ago}",
        location=location, description="Build things.", posted_at=posted,
        direct_apply_url=f"https://acme.example/jobs/{title.replace(' ', '')}{days_ago}", **kw)
    for name in tags:
        tag, _ = Tag.objects.get_or_create(name=name, defaults={"slug": name})
        job.tags.add(tag)
    return job


def _profile(user, **kw):
    profile = CareerProfile(user=user, skills=["python", "django"], experience_years=4, **kw)
    profile.desired_locations = ["Cairo"]
    profile.save()
    return profile


@pytest.fixture
def setup():
    user = User.objects.create_user(email="match@example.com", password="x-123456789")
    profile = _profile(user)
    company = Company.objects.create(name="Acme", slug="acme")
    return user, profile, company


def _visible(qs_jobs):
    """Treat the given jobs as the public visible set (the real filter needs verified links)."""
    ids = [j.pk for j in qs_jobs]
    return mock.patch("apps.jobs.visibility.public_visible_jobs", lambda: Job.objects.filter(pk__in=ids))


def test_profile_is_the_canonical_career_profile(setup):
    """Review fix: the job page reads CareerProfile, so the interface must too (users.UserProfile is deprecated)."""
    user, profile, _company = setup
    assert interface.profile_for(user) == profile
    assert isinstance(interface.profile_for(user), CareerProfile)


def test_user_with_only_a_career_profile_gets_matches(setup):
    user, _profile_, company = setup
    from apps.users.models import UserProfile as DeprecatedProfile

    assert not DeprecatedProfile.objects.filter(user=user).exists()
    job = _job(company, "Python Developer", tags=["python"])
    with _visible([job]):
        assert [r["id"] for r in interface.jobs_for_user(user, since_hours=24)] == [job.id]


def test_score_matches_the_job_page_fit(setup):
    """The job page (job_page_facts.fit_skills) and the interface read the same profile and the same engine."""
    from apps.jobs.job_page_facts import fit_skills

    user, profile, company = setup
    job = _job(company, "Backend Engineer", tags=["python", "kubernetes"])
    page_profile = CareerProfile.objects.filter(user=user).first()
    assert interface.profile_for(user).pk == page_profile.pk
    assert interface.score(profile, job).overall_score == unified_matching_engine.score(page_profile, job)
    assert fit_skills(user, job) is not None


def test_rank_puts_the_better_fit_first_and_drops_below_min_score(setup):
    _user, profile, company = setup
    good = _job(company, "Python Developer", tags=["python", "django"])
    weak = _job(company, "Nurse", location="Riyadh", tags=["nursing"], days_ago=1)
    ranked = interface.rank(profile, [weak, good])
    assert [j for j, _ in ranked][0] == good
    cut = interface.score(profile, good).overall_score
    kept = interface.rank(profile, [weak, good], min_score=cut)
    assert [j for j, _ in kept] == [good]


def test_rank_puts_eligible_first_and_keeps_input_order_on_ties(setup):
    _user, profile, company = setup
    profile.min_salary = 50000
    a = _job(company, "Python Developer A", tags=["python"], salary_min=60000, salary_max=70000)
    b = _job(company, "Python Developer B", tags=["python"], salary_min=60000, salary_max=70000, days_ago=1)
    poor = _job(company, "Python Developer C", tags=["python", "django"], salary_min=1000, salary_max=2000,
                days_ago=2)
    ranked = interface.rank(profile, [a, b, poor])
    assert [j for j, _ in ranked] == [a, b, poor]
    assert not ranked[-1][1].eligible
    assert [j for j, _ in interface.rank(profile, [b, a])] == [b, a]


def test_jobs_for_user_drops_jobs_the_person_is_not_eligible_for(setup):
    user, profile, company = setup
    profile.min_salary = 50000
    profile.save()
    fine = _job(company, "Python Developer", tags=["python"], salary_min=60000, salary_max=70000)
    low = _job(company, "Django Developer", tags=["python", "django"], salary_min=1000, salary_max=2000, days_ago=1)
    with _visible([fine, low]):
        rows = interface.jobs_for_user(user, since_hours=24)
    assert [r["id"] for r in rows] == [fine.id]


def test_jobs_for_user_email_shape(setup):
    user, profile, company = setup
    new = _job(company, "Python Developer", tags=["python"])
    with _visible([new]):
        rows = interface.jobs_for_user(user, since_hours=24, limit=5)
    row = rows[0]
    for key in ("id", "uuid", "slug", "title", "company", "location", "country", "match_score", "url", "posted_at"):
        assert key in row
    assert row["country"] == ""
    assert row["match_score"] == round(unified_matching_engine.score(profile, new))


def test_window_edge_counts_whole_local_days(setup):
    """posted_at is a date in the project timezone: 24 hours = yesterday and today, not two days ago."""
    user, _profile_, company = setup
    today = _job(company, "Python Developer", tags=["python"], days_ago=0)
    yesterday = _job(company, "Django Developer", tags=["django"], days_ago=1)
    two_days = _job(company, "Python Engineer", tags=["python"], days_ago=2)
    with _visible([today, yesterday, two_days]):
        ids = {r["id"] for r in interface.jobs_for_user(user, since_hours=24, limit=10)}
        week = {r["id"] for r in interface.jobs_for_user(user, since_hours=48, limit=10)}
    assert ids == {today.id, yesterday.id}
    assert week == {today.id, yesterday.id, two_days.id}
    assert interface.window_start(24) == timezone.localdate() - timedelta(days=1)
    assert interface.window_start(168) == timezone.localdate() - timedelta(days=7)


def test_limit_caps_the_rows(setup):
    user, _profile_, company = setup
    jobs = [_job(company, f"Python Developer {i}", tags=["python"], days_ago=0) for i in range(4)]
    with _visible(jobs):
        assert len(interface.jobs_for_user(user, since_hours=24, limit=2)) == 2


def test_candidate_cap_looks_at_the_newest_jobs_first(setup):
    """posted_at is NOT NULL today; the query still orders nulls last in case that ever changes."""
    user, _profile_, company = setup
    older = _job(company, "Python Developer Old", tags=["python"], days_ago=3)
    newest = _job(company, "Python Developer New", tags=["python"], days_ago=0)
    with _visible([older, newest]), mock.patch.object(interface, "CANDIDATE_CAP", 1):
        rows = interface.jobs_for_user(user, since_hours=None, limit=5)
    assert [r["id"] for r in rows] == [newest.id]


def test_jobs_for_user_without_profile_is_empty():
    user = User.objects.create_user(email="noprofile@example.com", password="x-123456789")
    assert interface.jobs_for_user(user) == []


def test_email_alert_adapter_uses_the_interface(setup):
    from apps.emails.matching import get_matching_jobs_for_user

    user, profile, company = setup
    job = _job(company, "Python Developer", tags=["python"])
    with _visible([job]):
        rows = get_matching_jobs_for_user(user, since_hours=24, limit=5)
    assert rows and rows[0]["match_score"] == round(unified_matching_engine.score(profile, job))


@mock.patch("apps.intelligence.career_ai.career_ai_service.invoke_model", return_value="Keep learning!")
@mock.patch("apps.emails.service.email_service.send_template_email", return_value=(True, "x"))
def test_weekly_digest_is_off_until_the_owner_turns_it_on(mock_send, _ai, setup):
    from apps.core.models import FeatureFlag
    from apps.emails.tasks import send_weekly_career_digest
    from apps.legal.models import MarketingPreference

    user, _profile_, company = setup
    user.role = "jobseeker"
    user.save(update_fields=["role"])
    MarketingPreference.objects.create(user=user, email_marketing_opt_in=True)
    job = _job(company, "Python Developer", tags=["python"], days_ago=2)
    FeatureFlag.objects.update_or_create(key="weekly_career_digest", defaults={"label": "x", "is_enabled": False})
    with _visible([job]):
        assert send_weekly_career_digest() == 0
    assert not mock_send.called


@mock.patch("apps.intelligence.career_ai.career_ai_service.invoke_model", return_value="Keep learning!")
@mock.patch("apps.emails.service.email_service.send_template_email", return_value=(True, "x"))
def test_weekly_digest_sends_real_matches(mock_send, _ai, setup):
    """Regression: the digest imported a module that does not exist, so it never sent. Now it does."""
    from apps.core.models import FeatureFlag
    from apps.emails.tasks import send_weekly_career_digest
    from apps.legal.models import MarketingPreference

    user, _profile_, company = setup
    user.role = "jobseeker"
    user.save(update_fields=["role"])
    MarketingPreference.objects.create(user=user, email_marketing_opt_in=True)
    FeatureFlag.objects.update_or_create(key="weekly_career_digest", defaults={"label": "x", "is_enabled": True})
    job = _job(company, "Python Developer", tags=["python"], days_ago=2)
    with _visible([job]):
        sent = send_weekly_career_digest()
    assert sent == 1
    ctx = mock_send.call_args.kwargs["context_data"]
    assert [j["slug"] for j in ctx["matching_jobs"]] == [job.slug]

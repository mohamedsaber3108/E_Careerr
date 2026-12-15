"""Decision 0011 / spec 14 T10: one matching interface, and the old call sites go through it."""
from datetime import timedelta
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.jobs.models import Company, Job
from apps.matching import interface
from apps.matching.engine import unified_matching_engine
from apps.users.models import UserProfile

pytestmark = pytest.mark.django_db
User = get_user_model()


def _job(company, title, location="Cairo, Egypt", days_ago=0, **kw):
    from apps.jobs.models import Tag

    tags = kw.pop("tags", [])
    job = Job.objects.create(
        company=company, title=title, slug=f"{title.lower().replace(' ', '-')}-{company.pk}-{days_ago}",
        location=location, description="Build things.", posted_at=timezone.now() - timedelta(days=days_ago),
        direct_apply_url=f"https://acme.example/jobs/{title.replace(' ', '')}{days_ago}", **kw)
    for name in tags:
        tag, _ = Tag.objects.get_or_create(name=name, defaults={"slug": name})
        job.tags.add(tag)
    return job


@pytest.fixture
def setup():
    user = User.objects.create_user(email="match@example.com", password="x-123456789")
    profile = UserProfile.objects.create(user=user, skills=["python", "django"], desired_locations=["Cairo"],
                                         experience_years=4)
    company = Company.objects.create(name="Acme", slug="acme")
    return user, profile, company


def _visible(qs_jobs):
    """Treat the given jobs as the public visible set (the real filter needs verified links)."""
    ids = [j.pk for j in qs_jobs]
    return mock.patch("apps.jobs.visibility.public_visible_jobs", lambda: Job.objects.filter(pk__in=ids))


def test_score_is_the_unified_engine(setup):
    _user, profile, company = setup
    job = _job(company, "Backend Engineer", tags=["python"])
    assert interface.score(profile, job).overall_score == unified_matching_engine.score(profile, job)


def test_rank_puts_the_better_fit_first_and_respects_min_score(setup):
    _user, profile, company = setup
    good = _job(company, "Python Developer", tags=["python", "django"])
    weak = _job(company, "Nurse", location="Riyadh", tags=["nursing"], days_ago=1)
    ranked = interface.rank(profile, [weak, good])
    assert [j for j, _ in ranked][0] == good
    assert all(r.overall_score >= 1 for _, r in interface.rank(profile, [weak, good], min_score=1))


def test_jobs_for_user_email_shape_and_window(setup):
    user, profile, company = setup
    new = _job(company, "Python Developer", tags=["python"])
    old = _job(company, "Django Developer", tags=["django"], days_ago=10)
    with _visible([new, old]):
        rows = interface.jobs_for_user(user, since_hours=24, limit=5)
    assert [r["id"] for r in rows] == [new.id]
    row = rows[0]
    for key in ("id", "uuid", "slug", "title", "company", "location", "match_score", "url", "posted_at"):
        assert key in row
    assert row["match_score"] == round(unified_matching_engine.score(profile, new))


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
def test_weekly_digest_sends_real_matches(mock_send, _ai, setup):
    """Regression: the digest imported a module that does not exist, so it never sent. Now it does."""
    from apps.career.models import CareerProfile
    from apps.emails.tasks import send_weekly_career_digest
    from apps.legal.models import MarketingPreference

    user, _profile, company = setup
    user.role = "jobseeker"
    user.save(update_fields=["role"])
    CareerProfile.objects.create(user=user)
    MarketingPreference.objects.create(user=user, email_marketing_opt_in=True)
    job = _job(company, "Python Developer", tags=["python"], days_ago=2)
    with _visible([job]):
        sent = send_weekly_career_digest()
    assert sent == 1
    ctx = mock_send.call_args.kwargs["context_data"]
    assert [j["slug"] for j in ctx["matching_jobs"]] == [job.slug]

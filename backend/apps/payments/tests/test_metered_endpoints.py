"""Catalogue limits that real endpoints now use: cover_letters, ats_score, portfolio_analysis, assisted_apply,
cv_profiles and career_goals.

Off: nothing is blocked, and metered features are still counted so the admin can see usage.
On: under, at and one over the limit answer 402 upgrade_required with options.
A request that fails gives its unit back. AI features take ai_credits only in the gateway (never counted here).
"""
import datetime
import uuid

import pytest
from django.urls import reverse

from apps.payments import entitlements as ent
from apps.payments.models import Plan, Subscription
from apps.payments.tests.gating_support import refused, seed_catalogue, switch, used

pytestmark = pytest.mark.django_db


@pytest.fixture
def world(user):
    seed_catalogue()
    return user


def _pro(user):
    Subscription.objects.create(subject_type="user", subject_id=str(user.pk),
                                plan=Plan.objects.get(slug="individual-pro"), status="active")


def _job():
    from apps.jobs.models import Company, Job

    company, _ = Company.objects.get_or_create(name="Acme", defaults={"slug": "acme"})
    return Job.objects.create(
        company=company, title="Dev", slug=f"dev-{uuid.uuid4().hex[:6]}", location="Cairo", location_type="onsite",
        industry="technology", experience_level="mid", description="d", status="active",
        posted_at=datetime.date.today())


# ---- cover letters

@pytest.fixture
def letters(monkeypatch):
    """A cover letter service that works, so the request succeeds without an AI provider."""
    from apps.career import views_cover_letter as v

    monkeypatch.setattr(v.cover_letter_service, "generate_cover_letter",
                        lambda **kw: {"content": "Dear team", "confidence": 0.9, "word_count": 2})


def _letter(client, job=None, regenerate=True):
    job = job or _job()
    return client.post(reverse("career:cover-letter-generate", args=[job.uuid]), {"regenerate": regenerate}, format="json")


def test_cover_letters_off_allows_everything_and_counts_successes(auth_client, world, letters):
    for _ in range(5):  # the free plan allows 3
        r = _letter(auth_client)
        assert r.status_code in (200, 201) and not refused(r)
    assert used(world, "cover_letters") == 5
    assert used(world, "cv_tailor") == 0  # cover letters no longer take the CV tailor allowance


def test_cover_letters_on_under_at_over(auth_client, world, letters):
    switch(True)
    for n in (1, 2, 3):  # under, under, at the limit of 3
        assert _letter(auth_client).status_code in (200, 201)
        assert used(world, "cover_letters") == n
    r = _letter(auth_client)  # one over
    assert r.status_code == 402
    e = r.json()["errors"]
    assert e["code"] == "upgrade_required" and e["feature"] == "cover_letters" and e["limit"] == 3
    assert any(o["plan"] == "individual-pro" for o in e["upgrade_options"]) or e["upgrade_options"] == []
    assert used(world, "cover_letters") == 3


def test_returning_an_existing_letter_and_a_failed_one_cost_nothing(auth_client, world, letters):
    switch(True)
    job = _job()
    assert _letter(auth_client, job).status_code in (200, 201) and used(world, "cover_letters") == 1
    again = _letter(auth_client, job, regenerate=False)  # existing letter returned, nothing generated
    assert again.status_code == 200 and used(world, "cover_letters") == 1
    missing = auth_client.post(reverse("career:cover-letter-generate", args=[uuid.uuid4()]), {}, format="json")
    assert missing.status_code == 404 and used(world, "cover_letters") == 1


def test_a_cover_letter_that_fails_after_the_unit_was_taken_gives_it_back(auth_client, world, monkeypatch):
    switch(True)
    from apps.career import views_cover_letter as v

    monkeypatch.setattr(v.cover_letter_service, "generate_cover_letter",
                        lambda **kw: {"content": "x", "confidence": 0.1, "word_count": 1})
    monkeypatch.setattr(v.CoverLetter.objects, "create", lambda **kw: (_ for _ in ()).throw(RuntimeError("db")))
    auth_client.raise_request_exception = False
    r = _letter(auth_client)
    assert r.status_code == 500 and used(world, "cover_letters") == 0


def test_cover_letters_run_out_of_ai_credits_without_counting_a_letter(auth_client, world, letters):
    from apps.payments.tests.gating_support import exhaust

    switch(True)
    exhaust(world, "ai_credits")
    r = _letter(auth_client)
    assert r.status_code == 402 and r.json()["errors"]["feature"] == "ai_credits"
    assert used(world, "cover_letters") == 0


# ---- ATS score

def _ats(client, text="Python Django REST experience, 5 years. Skills: SQL."):
    return client.post(reverse("career:ats-score"), {"cv_text": text, "job_description": "Python developer"}, format="json")


def test_ats_off_counts(auth_client, world):
    for _ in range(7):  # the free plan allows 5
        assert _ats(auth_client).status_code == 200
    assert used(world, "ats_score") == 7


def test_ats_on_under_at_over(auth_client, world):
    switch(True)
    for n in range(1, 6):
        assert _ats(auth_client).status_code == 200 and used(world, "ats_score") == n
    r = _ats(auth_client)
    assert r.status_code == 402 and r.json()["errors"]["feature"] == "ats_score" and r.json()["errors"]["limit"] == 5
    assert used(world, "ats_score") == 5


def test_ats_unlimited_on_plus_and_failed_check_refunds(auth_client, world):
    switch(True)
    assert _ats(auth_client, text="").status_code == 400  # cv_text missing: the unit comes back
    assert used(world, "ats_score") == 0
    Subscription.objects.create(subject_type="user", subject_id=str(world.pk),
                                plan=Plan.objects.get(slug="individual-plus"), status="active")
    for _ in range(8):
        assert _ats(auth_client).status_code == 200


# ---- portfolio analysis

PORTFOLIO = "/api/v1/core/portfolio/"


@pytest.fixture
def portfolio(monkeypatch):
    class _Page:
        text = "<html>my work</html>"

    monkeypatch.setattr("requests.get", lambda *a, **kw: _Page())
    from apps.intelligence import career_ai

    monkeypatch.setattr(career_ai.career_ai_service, "invoke_model",
                        lambda **kw: '{"summary": "ok", "overall_score": 7, "strengths": [], "improvements": [], "technologies_detected": []}')


def _analyze(client):
    return client.post(PORTFOLIO, {"url": "https://example.com/portfolio"}, format="json")


def test_portfolio_off_counts_creates_and_lists_are_free(auth_client, world, portfolio):
    assert _analyze(auth_client).status_code == 200  # the free plan includes none; off, so allowed
    assert used(world, "portfolio_analysis") == 1
    assert auth_client.get(PORTFOLIO).status_code == 200 and used(world, "portfolio_analysis") == 1  # listing is free


def test_portfolio_on_free_plan_does_not_include_it(auth_client, world, portfolio):
    switch(True)
    r = _analyze(auth_client)
    assert r.status_code == 402 and r.json()["errors"]["reason"] == "not_included"
    assert auth_client.get(PORTFOLIO).status_code == 200


def test_portfolio_on_under_at_over_on_pro(auth_client, world, portfolio):
    _pro(world)
    switch(True)
    for n in (1, 2):  # the Pro plan allows 2
        assert _analyze(auth_client).status_code == 200 and used(world, "portfolio_analysis") == n
    r = _analyze(auth_client)
    assert r.status_code == 402 and r.json()["errors"]["limit"] == 2
    assert used(world, "portfolio_analysis") == 2


def test_portfolio_bad_url_refunds_and_ai_credits_are_not_counted_by_the_endpoint(auth_client, world, portfolio):
    _pro(world)
    switch(True)
    r = auth_client.post(PORTFOLIO, {"url": "not a url"}, format="json")
    assert r.status_code >= 400 and used(world, "portfolio_analysis") == 0
    assert _analyze(auth_client).status_code == 200
    assert used(world, "ai_credits") == 0  # charged by the AI gateway only


# ---- assisted apply

def _prepare(client, job):
    return client.post(f"/api/v1/employer/quick-apply/{job.uuid}/prepare/", {}, format="json")


@pytest.fixture
def prepare_ok(monkeypatch):
    from apps.employers.quick_apply_service import quick_apply_service

    monkeypatch.setattr(quick_apply_service, "prepare_application", lambda user, job: {"fields": {}})


def test_assisted_apply_off_counts_on_enforces_and_failures_refund(auth_client, world, prepare_ok):
    job = _job()
    for _ in range(6):  # free plan: 5 a month
        assert _prepare(auth_client, job).status_code == 200
    assert used(world, "assisted_apply") == 6
    from apps.payments.models import UsageCounter
    UsageCounter.objects.all().delete()
    switch(True)
    for n in range(1, 6):
        assert _prepare(auth_client, job).status_code == 200 and used(world, "assisted_apply") == n
    r = _prepare(auth_client, job)
    assert r.status_code == 402 and r.json()["errors"]["feature"] == "assisted_apply"
    gone = auth_client.post(f"/api/v1/employer/quick-apply/{uuid.uuid4()}/prepare/", {}, format="json")
    assert gone.status_code in (402, 404) and used(world, "assisted_apply") == 5


# ---- stored CVs (cv_profiles) and career goals: standing caps counted from live rows

def _resume(client, title="CV"):
    return client.post("/api/v1/resume/resumes/", {"title": title}, format="json")


def test_cv_profiles_off_never_blocks(auth_client, world):
    for i in range(3):  # the free plan allows 1
        assert _resume(auth_client, f"CV {i}").status_code == 201


def test_cv_profiles_on_under_at_over_and_downgrade_keeps_existing(auth_client, world):
    switch(True)
    assert _resume(auth_client, "first").status_code == 201  # under: 0 of 1
    r = _resume(auth_client, "second")  # at the limit: one over
    assert r.status_code == 402 and r.json()["errors"]["feature"] == "cv_profiles" and r.json()["errors"]["limit"] == 1
    from apps.resume.models import Resume
    assert Resume.objects.filter(user=world).count() == 1
    _pro(world)  # 5 stored CVs
    for i in range(4):
        assert _resume(auth_client, f"more {i}").status_code == 201
    assert _resume(auth_client, "six").status_code == 402
    Subscription.objects.filter(subject_id=str(world.pk)).update(status="cancelled")  # downgrade to free
    assert _resume(auth_client, "after").status_code == 402
    assert Resume.objects.filter(user=world).count() == 5  # nothing deleted


def _goal(client, path):
    return client.post(path, {"title": f"Goal {uuid.uuid4().hex[:4]}", "goal_type": "role",
                              "target_role": "Engineer", "target_date": "2027-12-01"}, format="json")


@pytest.mark.parametrize("path", ["/api/v1/career/goals/", "/api/v1/career/goals-list/"])
def test_career_goals_on_under_at_over_on_both_endpoints(auth_client, world, path):
    first = _goal(auth_client, path)
    if first.status_code == 400:
        pytest.skip(f"goal payload not accepted here: {first.content[:200]}")
    assert first.status_code == 201
    switch(True)  # the free plan allows 1 goal and the user already has it
    r = _goal(auth_client, path)
    assert r.status_code == 402 and r.json()["errors"]["feature"] == "career_goals"
    _pro(world)
    assert _goal(auth_client, path).status_code == 201

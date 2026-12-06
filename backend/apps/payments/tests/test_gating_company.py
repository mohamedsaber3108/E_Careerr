"""Spec 07 task 3: company features (job posts, candidate search, seats, talent pools, AI ranking).

Featured jobs, employer branding, analytics level and API access have no employer route in the code yet,
so there is nothing to gate yet.
"""
import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.employers.models import EmployerProfile, EmployerTeamMember, JobPosting
from apps.jobs.models import Company
from apps.payments import entitlements as ent
from apps.payments.models import Plan, Subscription
from apps.payments.tests.gating_support import exhaust, refused, seed_catalogue, switch, used

pytestmark = pytest.mark.django_db

BASE = "/api/v1/employer/"


@pytest.fixture
def world(django_user_model):
    seed_catalogue()  # employer-free: 1 job post, 10 candidate searches, 1 seat, no pools, no AI ranking
    company = Company.objects.create(name="Gate Corp", slug="gate-corp", industry="technology",
                                     website="https://gatecorp.example.com", is_active=True)
    user = django_user_model.objects.create_user(email="owner@gatecorp.example.com", password="Pass1234!",
                                                 role="employer")
    EmployerProfile.objects.create(user=user, company=company, job_title="CEO", is_verified=True)
    EmployerTeamMember.objects.create(user=user, company=company, role="owner", is_active=True,
                                      accepted_at=timezone.now())
    client = APIClient()
    client.force_authenticate(user=user)
    return {"client": client, "company": company, "user": user}


def _invite(w):
    return w["client"].post(BASE + "team/invite/", {"email": "x@example.com", "role": "recruiter"}, format="json")


def _pool(w):
    return w["client"].post(BASE + "talent-pools/", {"name": "Pool"}, format="json")


def _rank(w):
    return w["client"].post(BASE + "rankings/rank/", {"job_id": 1, "rank_all": True}, format="json")


def test_off_by_default_changes_nothing(world):
    assert not refused(_invite(world))
    assert _pool(world).status_code == 201
    assert not refused(_rank(world))
    assert used(world["company"], "ai_ranking") == 0


def test_on_seats_use_the_company_plan(world):
    switch(True)
    r = _invite(world)  # the owner already fills the single free seat
    assert r.status_code == 402
    assert r.json()["errors"]["feature"] == "seats" and r.json()["errors"]["limit"] == 1


def test_on_talent_pools_not_included_in_free_plan(world):
    switch(True)
    r = _pool(world)
    assert r.status_code == 402 and r.json()["errors"]["feature"] == "talent_pools"


def test_on_talent_pools_allowed_on_growth(world):
    switch(True)
    Subscription.objects.create(subject_type="company", subject_id=str(world["company"].pk),
                                plan=Plan.objects.get(slug="employer-growth"), status="active")
    assert _pool(world).status_code == 201


def test_on_ai_ranking_needs_a_plan_with_ranking(world):
    switch(True)
    r = _rank(world)
    assert r.status_code == 402
    errors = r.json()["errors"]
    assert errors["feature"] == "ai_ranking" and errors["reason"] == "not_included"


def test_on_ai_ranking_is_per_company_and_a_failed_rank_costs_nothing(world):
    switch(True)
    Subscription.objects.create(subject_type="company", subject_id=str(world["company"].pk),
                                plan=Plan.objects.get(slug="employer-growth"), status="active")
    r = _rank(world)  # job 1 does not exist, so the request fails and the unit is given back
    assert r.status_code >= 400 and not refused(r)
    assert used(world["company"], "ai_ranking") == 0
    exhaust(world["company"], "ai_ranking")
    assert _rank(world).status_code == 402


def test_on_job_post_cap_counts_existing_postings(world):
    switch(True)
    JobPosting.objects.create(employer=world["user"].employer_profile, company=world["company"], title="One",
                              description="d", status="active")
    r = world["client"].post(BASE + "jobs/", {"title": "Two", "description": "d", "requirements": "r",
                                              "employment_type": "full_time", "experience_level": "mid",
                                              "remote_type": "onsite", "location": "Cairo",
                                              "apply_url": "https://gatecorp.example.com/careers/two"}, format="json")
    assert r.status_code == 402 and r.json()["errors"]["feature"] == "job_posts_active"


def test_company_features_never_resolve_against_the_individual_plan(world):
    switch(True)
    assert ent.pick_subject(world["user"], "talent_pools").type == "company"
    assert ent.pick_subject(world["user"], "cv_tailor").type == "user"

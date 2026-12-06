"""AUDIT section 9: plan quotas with entitlements_enforced ON.

Under, at and one over the limit; the last unit under parallel requests; a failed request keeps its unit; a
downgrade limits new actions only; and the monthly reset at midnight in Africa/Cairo.

Parallel requests: on SQLite (the test database here) there are no row locks and threads share one connection,
so the race is tested at transaction level: five requests all pass the read-side check at the same moment (the
stale-read case) and only the single conditional UPDATE decides. The real-thread version runs on PostgreSQL only.
"""
from datetime import datetime, timezone as dt_tz

import pytest
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from apps.employers.models import EmployerProfile, EmployerTeamMember, JobPosting
from apps.jobs.models import Company
from apps.payments import entitlements as ent
from apps.payments.models import Plan, Subscription, UsageCounter
from apps.payments.tests.gating_support import seed_catalogue, switch, used

pytestmark = pytest.mark.django_db
BASE = "/api/v1/employer/"
JOB = {"title": "Two", "description": "d", "requirements": "r", "employment_type": "full_time",
       "experience_level": "mid", "remote_type": "onsite", "location": "Cairo",
       "apply_url": "https://gatecorp.example.com/careers/two"}


@pytest.fixture
def person(django_user_model):
    seed_catalogue()
    switch(True)
    return django_user_model.objects.create_user(email="q-person@example.test", password="Pass1234!", role="jobseeker")


@pytest.fixture
def employer(django_user_model):
    seed_catalogue()
    switch(True)
    company = Company.objects.create(name="Quota Corp", slug="quota-corp", industry="technology",
                                     website="https://gatecorp.example.com", is_active=True)
    user = django_user_model.objects.create_user(email="owner@gatecorp.example.com", password="Pass1234!",
                                                 role="employer")
    EmployerProfile.objects.create(user=user, company=company, job_title="CEO", is_verified=True)
    EmployerTeamMember.objects.create(user=user, company=company, role="owner", is_active=True,
                                      accepted_at=timezone.now())
    client = APIClient()
    client.force_authenticate(user=user)
    return {"client": client, "company": company, "user": user}


def _plan(subject_type, subject_id, slug):
    return Subscription.objects.create(subject_type=subject_type, subject_id=str(subject_id),
                                       plan=Plan.objects.get(slug=slug), status="active")


# ---- under, at and one over

@pytest.mark.parametrize("key,plan,limit", [("cover_letters", "individual-free", 3), ("ats_score", "individual-free", 5),
                                            ("portfolio_analysis", "individual-pro", 2)])
def test_monthly_quotas_under_at_and_one_over(person, key, plan, limit):
    _plan("user", person.pk, plan)
    assert ent.resolve(person, key).value == limit
    for n in range(1, limit):  # under the limit
        ent.consume(person, key)
        assert used(person, key) == n
    ent.consume(person, key)  # exactly at the limit: the last unit is allowed
    assert used(person, key) == limit
    with pytest.raises(ent.EntitlementDenied) as e:  # one over
        ent.consume(person, key)
    assert e.value.errors_payload["reason"] == "limit_reached" and e.value.errors_payload["limit"] == limit
    assert used(person, key) == limit  # the refused call took nothing


def test_a_quota_of_zero_is_not_included(person):
    with pytest.raises(ent.EntitlementDenied) as e:
        ent.consume(person, "portfolio_analysis")  # free plan: 0
    assert e.value.errors_payload["reason"] == "not_included"
    assert used(person, "portfolio_analysis") == 0


def test_job_posts_under_at_and_one_over(employer):
    c = employer["client"]
    assert c.post(BASE + "jobs/", JOB, format="json").status_code == 201  # free plan: 1 post, none yet (under)
    r = c.post(BASE + "jobs/", JOB | {"title": "Three"}, format="json")  # now at the limit: one over
    assert r.status_code == 402 and r.json()["errors"]["limit"] == 1
    assert JobPosting.objects.filter(company=employer["company"]).count() == 1


def test_team_seats_under_at_and_one_over(employer):
    c = employer["client"]
    r = c.post(BASE + "team/invite/", {"email": "a@example.com", "role": "recruiter"}, format="json")
    assert r.status_code == 402 and r.json()["errors"]["feature"] == "seats"  # the owner fills the one free seat
    _plan("company", employer["company"].pk, "employer-starter")  # 2 seats
    ok = c.post(BASE + "team/invite/", {"email": "b@example.com", "role": "recruiter"}, format="json")
    assert ok.status_code == 201  # 1 of 2 used, this fills the last seat
    over = c.post(BASE + "team/invite/", {"email": "c@example.com", "role": "recruiter"}, format="json")
    assert over.status_code == 402
    assert EmployerTeamMember.objects.filter(company=employer["company"], is_active=True).count() == 2


# ---- the last unit under parallel requests

def test_five_requests_at_the_last_unit_cannot_overshoot_even_with_a_stale_read(person, monkeypatch):
    """Transaction level (SQLite): all five pass the read-side check, the conditional UPDATE decides."""
    _plan("user", person.pk, "individual-free")  # ats_score 5
    for _ in range(4):
        ent.consume(person, "ats_score")
    monkeypatch.setattr(ent, "_allowed", lambda r, amount, used_now: None)  # every racer saw "room left"
    results = []
    for _ in range(5):
        try:
            ent.consume(person, "ats_score")
            results.append("ok")
        except ent.EntitlementDenied as e:
            results.append(e.errors_payload["reason"])
    assert results == ["ok"] + ["limit_reached"] * 4
    assert UsageCounter.objects.get(feature__key="ats_score").used == 5


def test_a_larger_request_than_what_is_left_is_refused_whole(person):
    _plan("user", person.pk, "individual-free")
    for _ in range(4):
        ent.consume(person, "ats_score")
    with pytest.raises(ent.EntitlementDenied):
        ent.consume(person, "ats_score", amount=2)
    assert used(person, "ats_score") == 4


def test_hold_runs_inside_one_transaction_and_rolls_back_on_refusal(employer):
    with ent.hold(employer["company"]):
        assert connection.in_atomic_block
        JobPosting.objects.create(employer=employer["user"].employer_profile, company=employer["company"],
                                  title="Tmp", description="d", status="active")
        with pytest.raises(ent.EntitlementDenied):
            ent.check(employer["company"], "job_posts_active", current=1)
    assert JobPosting.objects.filter(title="Tmp").exists()  # committed by the caller, not by hold
    with pytest.raises(ent.EntitlementDenied):
        with ent.hold(employer["company"]):
            JobPosting.objects.create(employer=employer["user"].employer_profile, company=employer["company"],
                                      title="Rolled back", description="d", status="active")
            ent.check(employer["company"], "job_posts_active", current=5)
    assert not JobPosting.objects.filter(title="Rolled back").exists()


@pytest.mark.django_db(transaction=True)
def test_five_threads_at_the_last_unit_on_a_real_database(django_user_model):
    if connection.vendor == "sqlite":
        pytest.skip("needs PostgreSQL: SQLite threads share one connection; the same rule is tested above")
    import threading

    seed_catalogue()
    switch(True)
    u = django_user_model.objects.create_user(email="q-thread@example.test", password="x", role="jobseeker")
    for _ in range(4):
        ent.consume(u, "ats_score")
    out = []

    def go():
        try:
            ent.consume(u, "ats_score")
            out.append("ok")
        except ent.EntitlementDenied:
            out.append("denied")
        finally:
            connection.close()

    threads = [threading.Thread(target=go) for _ in range(5)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(out) == ["denied"] * 4 + ["ok"]
    assert UsageCounter.objects.get(feature__key="ats_score").used == 5


# ---- a failed operation does not use a unit

@override_settings(ROOT_URLCONF="apps.payments.tests.quota_urls")
def test_a_failed_request_gives_its_unit_back(person):
    c = APIClient()
    c.force_authenticate(person)
    c.raise_request_exception = False
    assert c.post("/q/ok/").status_code == 200 and used(person, "cv_tailor") == 1
    assert c.post("/q/invalid/").status_code == 400 and used(person, "cv_tailor") == 1  # 400: unit returned
    assert c.post("/q/boom/").status_code == 500 and used(person, "cv_tailor") == 1  # error: unit returned
    assert c.post("/q/denied-later/").status_code == 403 and used(person, "cv_tailor") == 1  # refused later
    for _ in range(2):
        assert c.post("/q/ok/").status_code == 200
    assert used(person, "cv_tailor") == 3  # free plan limit
    assert c.post("/q/ok/").status_code == 402  # one over: refused, and it took nothing
    assert used(person, "cv_tailor") == 3
    assert c.post("/q/invalid/").status_code == 402  # refused before the view, still nothing taken
    assert used(person, "cv_tailor") == 3


def test_the_refund_never_goes_below_zero_and_skips_gateway_charged_units(person):
    ent.refund(person, "cv_tailor", 5, ent.period_start("month"))  # nothing to give back
    assert used(person, "cv_tailor") == 0
    taken = []
    token = ent._taken.set(taken)
    try:
        ent.consume(person, "cv_tailor")
        ent.consume(person, "ai_credits")  # charged by the AI gateway after the provider call
    finally:
        ent._taken.reset(token)
    assert [t[1] for t in taken] == ["cv_tailor"]


# ---- downgrade

def test_downgrade_limits_new_actions_and_keeps_existing_data(employer):
    c = employer["client"]
    sub = _plan("company", employer["company"].pk, "employer-growth")  # 25 posts
    profile = employer["user"].employer_profile
    posts = [JobPosting.objects.create(employer=profile, company=employer["company"], title=f"Post {i}",
                                       description="d", status="draft") for i in range(3)]
    assert c.post(BASE + "jobs/", JOB, format="json").status_code == 201  # 3 of 25
    sub.status = "cancelled"  # downgrade: back to the free plan (1 post)
    sub.save()
    assert ent.plan_for(ent.subject_of(employer["company"])).slug == "employer-free"
    r = c.post(BASE + "jobs/", JOB | {"title": "After"}, format="json")
    assert r.status_code == 402 and r.json()["errors"]["limit"] == 1
    assert JobPosting.objects.filter(company=employer["company"]).count() == 4  # nothing deleted
    assert all(JobPosting.objects.filter(pk=p.pk, status="draft").exists() for p in posts)
    edit = c.patch(f"{BASE}jobs/{posts[0].pk}/", JOB | {"title": "Renamed"}, format="json")
    assert edit.status_code == 200, edit.content  # existing (draft) posts stay editable


def test_downgrade_applies_the_lower_monthly_limit_to_new_use_only(person):
    sub = _plan("user", person.pk, "individual-pro")  # cover_letters 40
    for _ in range(10):
        ent.consume(person, "cover_letters")
    sub.status = "expired"
    sub.save()  # free plan: 3
    assert ent.resolve(person, "cover_letters").value == 3
    with pytest.raises(ent.EntitlementDenied):
        ent.consume(person, "cover_letters")
    assert used(person, "cover_letters") == 10  # the count already made is kept


# ---- monthly reset in Africa/Cairo

def _at(monkeypatch, y, mo, d, h, mi):
    monkeypatch.setattr(timezone, "now", lambda: datetime(y, mo, d, h, mi, tzinfo=dt_tz.utc))


@pytest.mark.parametrize("utc,expected", [
    ((2026, 12, 31, 21, 59), "2026-12-01"),  # 23:59 Cairo (UTC+2): still December
    ((2026, 12, 31, 22, 0), "2027-01-01"),   # 00:00 Cairo: January, although UTC is still 31 December
    ((2026, 11, 30, 22, 30), "2026-12-01"),
    ((2026, 6, 30, 20, 59), "2026-06-01"),   # 23:59 Cairo (summer time, UTC+3): still June
    ((2026, 6, 30, 21, 0), "2026-07-01"),    # 00:00 Cairo: July
])
def test_month_turns_at_midnight_in_cairo(monkeypatch, utc, expected):
    _at(monkeypatch, *utc)
    assert ent.period_start("month").isoformat() == expected


def test_year_turns_at_midnight_in_cairo(monkeypatch):
    _at(monkeypatch, 2026, 12, 31, 22, 0)
    assert ent.period_start("year").isoformat() == "2027-01-01"


def test_allowance_is_used_up_in_december_and_back_in_january_cairo_time(person, monkeypatch):
    _plan("user", person.pk, "individual-free")
    _at(monkeypatch, 2026, 12, 31, 21, 30)  # 23:30 Cairo
    for _ in range(5):
        ent.consume(person, "ats_score")
    with pytest.raises(ent.EntitlementDenied):
        ent.consume(person, "ats_score")
    _at(monkeypatch, 2026, 12, 31, 22, 30)  # 00:30 Cairo, 1 January
    assert used(person, "ats_score") == 0
    ent.consume(person, "ats_score")
    assert used(person, "ats_score") == 1
    assert sorted(UsageCounter.objects.filter(feature__key="ats_score").values_list("period_start", "used")) == [
        (datetime(2026, 12, 1).date(), 5), (datetime(2027, 1, 1).date(), 1)]


def test_billing_month_start_is_cairo_midnight_and_the_zone_is_a_setting(monkeypatch):
    _at(monkeypatch, 2026, 12, 31, 22, 30)
    start = ent.billing_month_start()
    assert start.isoformat() == "2027-01-01T00:00:00+02:00"
    assert start.astimezone(dt_tz.utc).isoformat() == "2026-12-31T22:00:00+00:00"
    with override_settings(BILLING_TIME_ZONE="UTC"):
        assert ent.period_start("month").isoformat() == "2026-12-01"


# ---- the refund middleware is cheap

def test_the_refund_middleware_runs_no_query_when_nothing_was_consumed(django_assert_num_queries):
    from django.http import HttpResponse
    from django.test import RequestFactory

    from apps.payments.entitlement_refund import RefundOnFailureMiddleware

    for status in (200, 400, 500):
        mw = RefundOnFailureMiddleware(lambda request, s=status: HttpResponse(status=s))
        with django_assert_num_queries(0):
            assert mw(RequestFactory().get("/x/")).status_code == status

    def boom(request):
        raise RuntimeError("x")

    with django_assert_num_queries(0):
        with pytest.raises(RuntimeError):
            RefundOnFailureMiddleware(boom)(RequestFactory().get("/x/"))
    assert ent._taken.get() is None  # the request-scoped list does not leak out of the request


@override_settings(ROOT_URLCONF="apps.payments.tests.quota_urls")
def test_a_request_that_consumed_something_refunds_with_one_update(person, django_assert_num_queries):
    c = APIClient()
    c.force_authenticate(person)
    c.post("/q/ok/")  # warm caches (flags, plan)
    with CaptureQueriesContext(connection) as q:
        assert c.post("/q/invalid/").status_code == 400
    updates = [x["sql"] for x in q.captured_queries if x["sql"].startswith("UPDATE") and "payments_usagecounter" in x["sql"]]
    assert len(updates) == 2  # one to take the unit, one to give it back

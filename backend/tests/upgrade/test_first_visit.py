"""Card 1.2: the first visit. Sign-up needs published policies; public numbers and country order come from the server."""
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.test import RequestFactory

from apps.accounts.adapters import AccountAdapter
from apps.core.flags import clear_cache
from apps.core.models import FeatureFlag
from apps.jobs.models import Company, Job
from apps.legal.models import PolicyAcceptance, PolicyVersion

pytestmark = pytest.mark.django_db
User = get_user_model()
URL = "/api/v1/auth/register/"
BODY = {"email": "first-visit@example.test", "first_name": "F", "last_name": "V",
        "password": "StrongPass1!x", "password_confirm": "StrongPass1!x"}


def test_no_live_policy_answers_409_and_creates_nobody(api_client):
    r = api_client.post(URL, BODY)
    assert r.status_code == 409 and r.json()["errors"]["code"] == "policies_not_published"
    assert not User.objects.filter(email=BODY["email"]).exists()


def test_one_missing_policy_is_enough_to_refuse(api_client, live_policies):
    PolicyVersion.objects.filter(document__slug="privacy").delete()
    assert api_client.post(URL, BODY).status_code == 409
    assert not AccountAdapter().is_open_for_signup(RequestFactory().get("/"))


def test_account_comes_with_two_acceptance_rows(api_client, live_policies):
    assert api_client.post(URL, BODY, HTTP_X_FORWARDED_FOR="not-an-ip").status_code == 201
    rows = PolicyAcceptance.objects.filter(user__email=BODY["email"], method="signup")
    assert {r.policy_version_id for r in rows} == {v.pk for v in live_policies}
    assert AccountAdapter().is_open_for_signup(RequestFactory().get("/"))


def test_a_failure_leaves_no_account_and_no_internal_text(api_client, live_policies):
    with mock.patch("apps.accounts.views.record_acceptance", side_effect=RuntimeError("secret table name")):
        r = api_client.post(URL, BODY)
    assert r.status_code == 400 and "secret" not in r.content.decode()
    assert r.json()["errors"]["error_id"]
    assert not User.objects.filter(email=BODY["email"]).exists()


def _job(title, location, company, **kw):
    return Job.objects.create(title=title, slug=title.lower(), location=location, company=company,
                              quality_state="probably_active", **{"posted_at": "2026-03-01", **kw})


def test_public_stats_count_only_visible_jobs(api_client):
    a, b = (Company.objects.create(name=n, slug=n.lower()) for n in ("Aco", "Bco"))
    _job("J1", "Cairo", a)
    _job("J2", "Cairo", a)
    _job("J3", "Berlin", b, is_expired=True)
    data = api_client.get("/api/v1/public/stats/").json()["data"]
    assert (data["open_jobs"], data["companies"], data["checked_24h"]) == (2, 1, 0)
    assert data["top_company"]["company"]["slug"] == "aco" and data["top_company"]["open_jobs"] == 2


def test_country_first_orders_only_while_the_switch_is_on_and_hides_nothing(api_client):
    c = Company.objects.create(name="Cco", slug="cco")
    _job("Home", "Cairo, Egypt", c, posted_at="2026-01-01")
    _job("Away", "Berlin", c, posted_at="2026-02-01")

    def titles(**extra):
        r = api_client.get("/api/v1/jobs/", {"prefer_country": "EG", "ordering": "-posted_at", **extra}).json()
        rows = r.get("results") or r["data"]
        return [j["title"] for j in (rows["results"] if isinstance(rows, dict) else rows)]

    assert titles() == ["Away", "Home"]
    FeatureFlag.objects.filter(key="country_first_jobs").update(is_enabled=True)
    clear_cache("country_first_jobs")
    assert titles() == ["Home", "Away"]
    assert titles(prefer_country="XX") == ["Away", "Home"]

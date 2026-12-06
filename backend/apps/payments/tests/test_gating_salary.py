"""Spec 07 task 3: salary insights. `basic` keeps the benchmark; market rates, insights and alerts need `full`."""
import pytest

from apps.payments.models import Feature, Grant, Subscription, Plan
from apps.payments.tests.gating_support import refused, seed_catalogue, switch

pytestmark = pytest.mark.django_db

FULL_ONLY = ["/api/v1/salary/market-rates/", "/api/v1/salary/insights/", "/api/v1/salary/alerts/"]


@pytest.fixture
def world(user):
    seed_catalogue()  # individual-free: salary_insights = basic
    return user


@pytest.mark.parametrize("url", FULL_ONLY)
def test_off_by_default_changes_nothing(auth_client, world, url):
    assert not refused(auth_client.get(url))


@pytest.mark.parametrize("url", FULL_ONLY)
def test_on_basic_plan_is_refused_with_upgrade_options(auth_client, world, url):
    switch(True)
    Plan.objects.filter(slug="individual-pro").update(is_public=True)
    r = auth_client.get(url)
    assert r.status_code == 402
    errors = r.json()["errors"]
    assert errors["feature"] == "salary_insights" and errors["limit"] == "basic"
    assert [o["plan"] for o in errors["upgrade_options"]][0] == "individual-pro"


def test_on_benchmark_stays_available_on_basic(auth_client, world):
    switch(True)
    assert not refused(auth_client.get("/api/v1/salary/benchmark/"))


@pytest.mark.parametrize("url", FULL_ONLY)
def test_on_pro_plan_passes(auth_client, world, url):
    switch(True)
    Subscription.objects.create(subject_type="user", subject_id=str(world.pk),
                                plan=Plan.objects.get(slug="individual-pro"), status="active")
    assert not refused(auth_client.get(url))

"""FT-14: salary figures need a sample-size floor, a date, a currency and Egypt first."""
from decimal import Decimal

import pytest
from django.test import override_settings

from apps.salary.models import MarketRate, SalaryBenchmark

BENCH = "/api/v1/salary/benchmark/"
RATES = "/api/v1/salary/market-rates/"


def _rate(role="Backend Engineer", location="Cairo, Egypt", level="mid", n=10, currency="EGP"):
    return MarketRate.objects.create(
        role=role, location=location, experience_level=level, currency=currency,
        percentile_25=Decimal("20000"), percentile_50=Decimal("30000"),
        percentile_75=Decimal("40000"), percentile_90=Decimal("50000"), sample_size=n,
    )


def _bench(client, **extra):
    params = {"role": "Backend Engineer", "location": "Cairo", "experience_level": "mid", "salary_min": "25000"}
    params.update(extra)
    return client.get(BENCH, params)


@pytest.mark.django_db
def test_benchmark_below_floor_says_insufficient_and_saves_nothing(auth_client, user):
    _rate(n=2)
    r = _bench(auth_client)
    assert r.status_code == 200, r.content
    d = r.json()["data"]
    assert d["insufficient_data"] is True
    assert d["sample_size"] == 2 and d["min_sample_size"] == 3
    assert d["currency"] == "EGP" and d["data_last_updated"]
    for key in ("market_median", "market_25th", "market_75th", "is_underpaid", "percentile_rank"):
        assert key not in d
    assert not SalaryBenchmark.objects.filter(user=user).exists()


@pytest.mark.django_db
def test_benchmark_at_floor_gives_range_with_facts(auth_client, user):
    _rate(n=3)
    d = _bench(auth_client).json()["data"]
    assert d["insufficient_data"] is False
    assert d["market_25th"] == "20000.00" and d["market_75th"] == "40000.00"
    assert d["sample_size"] == 3 and d["currency"] == "EGP" and d["data_last_updated"]
    assert SalaryBenchmark.objects.filter(user=user).count() == 1


@pytest.mark.django_db
def test_benchmark_picks_best_sampled_row(auth_client):
    _rate(location="Cairo, Egypt", n=3)
    _rate(location="New Cairo, Egypt", n=40)
    d = _bench(auth_client).json()["data"]
    assert d["sample_size"] == 40 and d["insufficient_data"] is False


@pytest.mark.django_db
def test_benchmark_prefers_exact_title_over_bigger_partial_match(auth_client):
    _rate(role="Engineer", n=4)
    _rate(role="Data Engineer", n=90)
    d = _bench(auth_client, role="Engineer").json()["data"]
    assert d["sample_size"] == 4


@pytest.mark.django_db
@override_settings(SALARY_MIN_SAMPLE_SIZE=20)
def test_floor_follows_setting_for_salary_page_and_job_page(auth_client):
    _rate(n=10)
    d = _bench(auth_client).json()["data"]
    assert d["insufficient_data"] is True and d["min_sample_size"] == 20
    from apps.jobs import job_page_facts

    assert job_page_facts._min_estimate_sample() == 20


@pytest.mark.django_db
def test_market_rates_hide_percentiles_below_floor_and_list_egypt_first(auth_client):
    _rate(role="Data Analyst", location="Dubai, UAE", n=50, currency="AED")
    _rate(role="Data Analyst", location="القاهرة", n=8)
    _rate(role="Data Analyst", location="Giza, Egypt", n=1)
    rows = auth_client.get(RATES, {"role": "Data"}).json()["data"]
    assert [r["location"] for r in rows] == ["القاهرة", "Giza, Egypt", "Dubai, UAE"]
    by_loc = {r["location"]: r for r in rows}
    thin = by_loc["Giza, Egypt"]
    assert thin["insufficient_data"] is True and thin["percentile_50"] is None and thin["sample_size"] == 1
    ok = by_loc["القاهرة"]
    assert ok["insufficient_data"] is False and ok["percentile_50"] == "30000.00"
    assert by_loc["Dubai, UAE"]["currency"] == "AED"

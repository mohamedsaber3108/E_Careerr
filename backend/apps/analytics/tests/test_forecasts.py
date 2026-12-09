"""ADM-23: forecaster math, minimum sample refusal, forecast page permission and content."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client
from django.urls import reverse
from django.utils import timezone, translation

from apps.analytics import admin as _analytics_admin  # noqa: F401  (registers the admin pages)
from apps.analytics import forecast, forecasts
from apps.events.models import EventLog

User = get_user_model()


# ── math (no database) ──
def test_seasonal_naive_repeats_last_week_with_interval_from_errors():
    week = [10, 20, 30, 40, 50, 60, 70]
    history = week * 5  # perfect weekly pattern: errors are all 0, interval collapses to the point
    res = forecast.forecast(history, 9)
    assert res["ok"] and res["n"] == 35 and res["method"] == "seasonal_naive"
    assert [r["point"] for r in res["rows"]] == [10, 20, 30, 40, 50, 60, 70, 10, 20]
    assert res["spread"] == 0 and all(r["low"] == r["point"] == r["high"] for r in res["rows"])


def test_interval_uses_error_spread_and_never_goes_below_zero():
    history = [0 if i % 7 == 0 else 3 + (i % 2) * 4 for i in range(28)]
    res = forecast.forecast(history, 7)
    errors = [history[i] - history[i - 7] for i in range(7, 28)]
    mean = sum(errors) / len(errors)
    sd = (sum((e - mean) ** 2 for e in errors) / (len(errors) - 1)) ** 0.5
    assert res["spread"] == round(sd, 3)
    for r in res["rows"]:
        assert r["low"] >= 0 and r["low"] <= r["point"] <= r["high"]
        assert r["high"] == round(r["point"] + forecast.Z * sd, 2)


def test_refuses_below_minimum_sample_and_says_why():
    res = forecast.forecast([1] * (forecast.MIN_SAMPLES - 1), 7)
    assert res == forecast.refusal(forecast.MIN_SAMPLES - 1) and res["ok"] is False
    assert res["reason"] == "not_enough_history"
    assert forecast.forecast([1] * forecast.MIN_SAMPLES, 7)["ok"] is True
    assert forecast.forecast([], 7)["ok"] is False


def test_minimum_cannot_be_set_under_two_seasons():
    assert forecast.forecast([1] * 13, 7, minimum=1)["ok"] is False


def test_backtest_compares_hidden_days_with_actuals():
    history = [10, 20, 30, 40, 50, 60, 70] * 5
    history[-1] = 100  # last actual day is far outside the range
    res = forecast.backtest(history, 7)
    assert res["ok"] and len(res["rows"]) == 7
    assert [r["actual"] for r in res["rows"]] == history[-7:]
    assert [r["inside"] for r in res["rows"]] == [True] * 6 + [False]
    assert res["inside_share"] == round(6 / 7, 3)
    assert forecast.backtest([1] * 30, 7)["ok"] is False  # 23 days left to learn from


# ── service and page ──
@pytest.fixture
def _flag(db):
    from apps.core.models import FeatureFlag

    FeatureFlag.objects.update_or_create(key="analytics_console", defaults={"label": "x", "is_enabled": True})
    cache.clear()


def _client(email, role="admin"):
    u = User.objects.create_user(email=email, password=None, role=role, is_staff=True)
    c = Client()
    c.force_login(u)
    return c


@pytest.mark.django_db
def test_series_is_zero_filled_and_ends_yesterday():
    u = User.objects.create_user(email="fc-s@example.test", password=None, role="jobseeker")
    y = timezone.now() - timedelta(days=1)
    EventLog.objects.create(event_type="job_applied", category="job", user=u, data={"source": "job_apply_view"})
    EventLog.objects.filter(user=u).update(created_at=y)
    values, first = forecasts.series("apply_clicks", days=10)
    # empty days before the first event are not history
    assert values == [1] and first == timezone.localdate() - timedelta(days=1)
    EventLog.objects.create(event_type="job_applied", category="job", user=u, data={"source": "job_apply_view"})
    EventLog.objects.filter(user=u, created_at__gt=y).update(created_at=timezone.now() - timedelta(days=4))
    values, first = forecasts.series("apply_clicks", days=10)
    assert values == [1, 0, 0, 1] and first == timezone.localdate() - timedelta(days=4)
    with pytest.raises(KeyError):
        forecasts.series("revenue_minor")


@pytest.mark.django_db
def test_page_shows_refusal_with_little_history_and_table_with_enough(_flag):
    c = _client("fc-a@example.test")
    r = c.get(reverse("admin:analytics_forecasts"))
    assert r.status_code == 200
    html = r.content.decode()
    assert html.count("data-refused") >= 4 and 'data-table="forecast"' not in html
    assert "seasonal_naive" in html and str(forecast.MIN_SAMPLES) in html
    u = User.objects.create_user(email="fc-b@example.test", password=None, role="jobseeker")
    for i in range(1, 61):
        e = EventLog.objects.create(event_type="job_viewed", category="job", user=u)
        EventLog.objects.filter(pk=e.pk).update(created_at=timezone.now() - timedelta(days=i))
    cache.clear()
    html = c.get(reverse("admin:analytics_forecasts"), {"horizon": 30}).content.decode()
    assert 'data-forecast="job_views"' in html and 'data-table="forecast"' in html and 'data-table="backtest"' in html


@pytest.mark.django_db
def test_page_is_arabic_and_refused_without_permission_or_switch(_flag):
    c = _client("fc-c@example.test")
    with translation.override("ar"):
        html = c.get(reverse("admin:analytics_forecasts"), HTTP_ACCEPT_LANGUAGE="ar").content.decode()
    assert "حجم العينة" in html
    p = _client("fc-plain@example.test", role="jobseeker")
    assert p.get(reverse("admin:analytics_forecasts")).status_code in (302, 403)
    from apps.core.models import FeatureFlag

    FeatureFlag.objects.filter(key="analytics_console").update(is_enabled=False)
    cache.clear()
    assert c.get(reverse("admin:analytics_forecasts")).status_code in (403, 404)

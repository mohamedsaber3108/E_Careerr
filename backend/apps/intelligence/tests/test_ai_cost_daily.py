"""Spec 13 task 3 (R2): AICostDaily nightly build, breakdowns and the cost centre page."""
from datetime import datetime, time, timedelta, timezone as dt_tz
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from apps.intelligence import costs
from apps.intelligence.models import AICostDaily, AIUsage
from apps.intelligence.tasks import build_ai_cost_daily

pytestmark = pytest.mark.django_db
User = get_user_model()
PLAIN_STATIC = "django.contrib.staticfiles.storage.StaticFilesStorage"


@pytest.fixture(autouse=True)
def _plain_static(settings):
    settings.STATICFILES_STORAGE = PLAIN_STATIC
    settings.STORAGES = {**settings.STORAGES, "staticfiles": {"BACKEND": PLAIN_STATIC}}
    from django.contrib.staticfiles import storage

    storage.staticfiles_storage._wrapped = storage.StaticFilesStorage()


def _usage(day, user=None, feature="rashid_chat", task="chat", model="m-1", cost="0.010000", tin=100, tout=10,
           cache_read=None, hour=12):
    u = AIUsage.objects.create(user=user, feature=feature, task=task, provider="anthropic", source="db",
                               model_id=model, tokens_in=tin, tokens_out=tout, cache_read_tokens=cache_read,
                               cost_usd=Decimal(cost))
    AIUsage.objects.filter(pk=u.pk).update(created_at=datetime.combine(day, time(hour), tzinfo=dt_tz.utc))
    return u


def test_rebuild_day_groups_by_user_feature_task_model_and_is_idempotent():
    day = timezone.now().date() - timedelta(days=1)
    a = User.objects.create_user(email="cost-a@example.test", password="x-123456789")
    _usage(day, a, cost="0.010000", cache_read=40)
    _usage(day, a, cost="0.020000", cache_read=None)
    _usage(day, a, feature="cv_tailor", cost="0.005000")
    _usage(day, None, feature="admin_agent", cost="0.100000")
    _usage(day - timedelta(days=1), a, cost="9.000000")  # another day: not counted
    assert costs.rebuild_day(day) == 3
    row = AICostDaily.objects.get(day=day, user=a, feature="rashid_chat")
    assert (row.calls, row.tokens_in, row.cache_read_tokens, row.cost_usd) == (2, 200, 40, Decimal("0.030000"))
    assert AICostDaily.objects.get(day=day, user=None).feature == "admin_agent"
    assert costs.rebuild_day(day) == 3 and AICostDaily.objects.filter(day=day).count() == 3
    assert AIUsage.objects.count() == 5  # the raw rows are never touched


def test_day_edges_are_utc_midnight():
    day = timezone.now().date() - timedelta(days=2)
    _usage(day, hour=0)
    _usage(day, hour=23)
    _usage(day + timedelta(days=1), hour=0)
    costs.rebuild_day(day)
    assert AICostDaily.objects.get(day=day).calls == 2


def test_plan_slug_comes_from_the_entitlement_engine(monkeypatch):
    from apps.payments import entitlements

    class P:
        slug = "pro-monthly"

    monkeypatch.setattr(entitlements, "plan_for", lambda subject: P() if subject.type == "user" else None)
    day = timezone.now().date()
    u = User.objects.create_user(email="cost-plan@example.test", password="x-123456789")
    _usage(day, u)
    costs.rebuild_day(day)
    assert AICostDaily.objects.get(day=day).plan == "pro-monthly"


def test_a_failing_plan_lookup_never_stops_the_build(monkeypatch):
    from apps.payments import entitlements

    def boom(subject):
        raise RuntimeError("db down")

    monkeypatch.setattr(entitlements, "plan_for", boom)
    day = timezone.now().date()
    _usage(day, User.objects.create_user(email="cost-boom@example.test", password="x-123456789"))
    assert costs.rebuild_day(day) == 1 and AICostDaily.objects.get(day=day).plan == ""


def test_task_builds_yesterday_and_today():
    today = timezone.now().date()
    _usage(today)
    _usage(today - timedelta(days=1))
    out = build_ai_cost_daily()
    assert set(out) == {str(today), str(today - timedelta(days=1))}
    assert AICostDaily.objects.count() == 2


def test_breakdown_sorts_by_cost_and_caps_users_at_20():
    day = timezone.now().date()
    for i in range(25):
        u = User.objects.create_user(email=f"cost-{i}@example.test", password="x-123456789")
        _usage(day, u, cost=f"0.{i + 1:06d}")
    _usage(day, None, feature="cv_tailor", model="m-2", cost="1.000000")
    costs.rebuild_day(day)
    data = costs.breakdown(day, day)
    assert len(data["by_user"]) == 20
    assert data["by_user"][0]["user_id"] is None  # the staff/system row costs most here
    assert [r["feature"] for r in data["by_feature"]][0] == "cv_tailor"
    assert data["totals"]["calls"] == 26 and data["built_days"] == 1


def test_cost_centre_page_needs_ai_config_and_shows_rows(client):
    day = timezone.now().date()
    u = User.objects.create_user(email="cost-page@example.test", password="x-123456789")
    _usage(day, u, feature="interview_eval", cost="0.250000")
    costs.rebuild_day(day)
    plain = User.objects.create_user(email="cost-plain@example.test", password="x-123456789")
    plain.is_staff = True
    plain.save(update_fields=["is_staff"])
    client.force_login(plain)
    assert client.get(reverse("admin:ai_costs")).status_code in (302, 403)
    boss = User.objects.create_superuser(email="cost-boss@example.test", password="x-123456789")
    client.force_login(boss)
    page = client.get(reverse("admin:ai_costs") + "?days=7").content.decode()
    assert "interview_eval" in page and "cost-page@example.test" in page and "0.25" in page
    assert client.get(reverse("admin:ai_costs") + "?days=abc").status_code == 200


def _plan_with_price(slug, amount, currency="EGP", interval="month"):
    from apps.payments.models_catalogue import Plan, PlanPrice

    plan = Plan.objects.create(slug=slug, name_en=slug)
    PlanPrice.objects.create(plan=plan, interval=interval, amount=amount, currency=currency, is_active=True)


def _cost_row(day, plan, user, cost):
    AICostDaily.objects.create(day=day, user=user, plan=plan, feature="f", task="t", model_id="m", cost_usd=Decimal(cost))


def test_plan_margin_usd_price_is_revenue_minus_cost():
    day = timezone.now().date()
    u = User.objects.create_user(email="m1@example.test", password="x-123456789")
    _plan_with_price("pro-usd", 3000, "USD")  # 30.00 USD a month
    _cost_row(day, "pro-usd", u, "5.000000")
    (row,) = costs.plan_margin(day - timedelta(days=29), day)  # 30 days: one month
    assert row["revenue"] == Decimal("30.00") and row["margin"] == Decimal("25.00")
    assert row["margin_pct"] == Decimal("83.3")


def test_plan_margin_egp_needs_the_rate_and_is_unknown_without_it(settings):
    day = timezone.now().date()
    u = User.objects.create_user(email="m2@example.test", password="x-123456789")
    _plan_with_price("pro-egp", 49900)  # 499.00 EGP a month
    _cost_row(day, "pro-egp", u, "2.000000")
    since = day - timedelta(days=29)
    settings.AI_COST_EGP_PER_USD = 0
    (row,) = costs.plan_margin(since, day)
    assert row["revenue"] == Decimal("499.00") and row["margin"] is None
    settings.AI_COST_EGP_PER_USD = 50
    (row,) = costs.plan_margin(since, day)
    assert row["margin"] == Decimal("399.00")


def test_plan_margin_without_a_price_and_cost_page_shows_it():
    day = timezone.now().date()
    u = User.objects.create_user(email="m3@example.test", password="x-123456789")
    _cost_row(day, "free", u, "1.000000")
    (row,) = costs.plan_margin(day, day)
    assert row["revenue"] is None and row["margin"] is None
    staff = User.objects.create_superuser(email="m-admin@example.test", password="x-123456789")
    from django.test import Client

    c = Client()
    c.force_login(staff)
    page = c.get(reverse("admin:ai_costs")).content.decode()
    assert "free" in page and ("Estimated margin" in page or "الهامش" in page)

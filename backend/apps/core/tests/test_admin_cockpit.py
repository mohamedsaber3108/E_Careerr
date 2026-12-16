"""Spec 13 R1: the owner cockpit. Today and 30-day tiles, and the BLOCKED list with links, all from real data."""
import re
from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.core import owner_blockers, rbac
from apps.core.models import AdminRoleAssignment, FeatureFlag
from apps.intelligence.models import AICostDaily, AIGatewayConfig
from apps.jobs.models import ApplyClick

User = get_user_model()
PLAIN_STATIC = "django.contrib.staticfiles.storage.StaticFilesStorage"


@pytest.fixture(autouse=True)
def _settings():
    cache.clear()
    with override_settings(ADMIN_MFA_REQUIRED=False, STATICFILES_STORAGE=PLAIN_STATIC):
        yield
    cache.clear()


def _staff(email, *, superuser=False, role=None):
    u = User.objects.create_user(email=email, password="Str0ng-pass-123!", role="candidate")
    u.is_staff, u.is_superuser = True, superuser
    u.save(update_fields=["is_staff", "is_superuser"])
    if role:
        AdminRoleAssignment.objects.create(user=u, role=role)
    return u


def _home(user):
    c = Client()
    c.force_login(user)
    return c.get(reverse("admin:index"))


def _blocked_keys(html):
    return re.findall(r'data-blocked="([a-z_]+)"', html)


@pytest.mark.django_db
def test_blocked_list_shows_what_is_really_missing_with_links():
    boss = _staff("cockpit-boss@example.test", superuser=True)
    html = _home(boss).content.decode()

    keys = _blocked_keys(html)
    assert {"ai_gateway", "egp_rate", "oncall", "ses_sns", "payments", "plan_limits"} <= set(keys)
    assert 'data-testid="blocked-items"' in html
    assert reverse("admin:ai_config") in html and reverse("admin:ai_costs") in html
    assert "AI_COST_EGP_PER_USD" in html  # a server setting names where to change it


@pytest.mark.django_db
def test_blocked_list_and_tiles_are_translated_to_arabic():
    boss = _staff("cockpit-ar@example.test", superuser=True)
    c = Client()
    c.force_login(boss)
    html = c.get(reverse("admin:index"), HTTP_ACCEPT_LANGUAGE="ar").content.decode()
    assert "بانتظارك" in html and "بوابة الذكاء الاصطناعي مطفأة" in html
    assert "نقرات التقديم، آخر 30 يومًا" in html and "المستخدمون: اليوم وآخر 30 يومًا (بتوقيت UTC)" in html


@pytest.mark.django_db
def test_an_item_disappears_when_it_is_fixed(settings):
    from apps.monitoring.models import OnCallContact

    boss = _staff("cockpit-fix@example.test", superuser=True)
    AIGatewayConfig.objects.create(enabled=True)
    OnCallContact.objects.create(name="Owner", email="owner@example.test", is_active=True)
    settings.AI_COST_EGP_PER_USD = 50
    settings.SES_SNS_TOPIC_ARN = "arn:aws:sns:eu-west-1:000000000000:ses-events"
    settings.SENTRY_DSN = "https://key@example.invalid/1"
    settings.PAYMENTS_ENABLED = True
    FeatureFlag.objects.update_or_create(key="entitlements_enforced", defaults={"label": "x", "is_enabled": True})

    html = _home(boss).content.decode()

    assert _blocked_keys(html) == []
    assert 'data-testid="blocked-items"' not in html


@pytest.mark.django_db
def test_blocked_list_is_only_for_people_who_run_the_platform():
    mod = _staff("cockpit-mod@example.test", role="job_moderator")
    assert owner_blockers.blocked_items(rbac.user_permissions(mod)) == []
    assert 'data-testid="blocked-items"' not in _home(mod).content.decode()


@pytest.mark.django_db
def test_today_and_30_day_tiles_count_real_rows():
    boss = _staff("cockpit-tiles@example.test", superuser=True)
    now = timezone.now()
    old = User.objects.create_user(email="old-member@example.test", password="x-123456789", role="candidate")
    User.objects.filter(pk=old.pk).update(date_joined=now - timedelta(days=20), last_login=now - timedelta(days=10))
    from apps.jobs.models import Company, Job

    company = Company.objects.create(name="Acme", slug="acme-cockpit")
    job = Job.objects.create(
        company=company, title="Analyst", slug="cockpit-1", location="Remote", location_type="remote",
        industry="technology", experience_level="senior", description="You will analyse data for the team.",
        source_url="https://board.example/l/1", direct_apply_url="https://acme.example/careers/cockpit-1",
        apply_url_verified=True, posted_at=now.date(), quality_state="direct_verified")
    for channel, outcome in (("external", ""), ("external", "finished"), ("assisted", "")):
        ApplyClick.objects.create(user=old, job=job, channel=channel, outcome=outcome)
    ApplyClick.objects.filter(channel="assisted").update(clicked_at=now - timedelta(days=40))  # outside 30 days

    from apps.core.admin_api_home import _activity, _applies

    activity = _activity()
    assert activity["signups_30d"] >= 2 and activity["signups_today"] >= 1  # the boss and the old member
    assert activity["active_30d"] >= 1 and activity["active_today"] >= 0
    applies = _applies()
    assert (applies["direct_30d"], applies["quick_30d"], applies["finished_30d"], applies["today"]) == (2, 0, 1, 2)

    html = _home(boss).content.decode()
    assert "2 direct applies, 0 quick applies" in html and "Users: today and last 30 days (UTC)" in html
    assert "signed in today" in html  # last_login moves on login, not on token refresh: the tile says so


@pytest.mark.django_db
def test_ai_cost_tile_shows_cost_and_unknown_margin_without_prices():
    from apps.core.admin_api_home import _ai_cost

    user = User.objects.create_user(email="cost-tile@example.test", password="x-123456789", role="candidate")
    AICostDaily.objects.create(day=timezone.now().date(), user=user, plan="", feature="f", cost_usd=Decimal("12.5"))
    AICostDaily.objects.create(day=timezone.now().date() - timedelta(days=45), user=user, feature="f",
                               cost_usd=Decimal("99"))  # older than 30 days
    tile = _ai_cost()
    assert tile["cost_30d_usd"] == 12.5 and tile["margin"] == {}

    boss = _staff("cockpit-ai@example.test", superuser=True)
    html = _home(boss).content.decode()
    assert "12.50 USD" in html and "Margin unknown" in html


@pytest.mark.django_db
def test_ai_cost_tile_adds_up_the_margin_per_currency():
    from apps.core.admin_api_home import _ai_cost
    from apps.payments.models_catalogue import Plan, PlanPrice

    user = User.objects.create_user(email="cost-margin@example.test", password="x-123456789", role="candidate")
    plan = Plan.objects.create(slug="cockpit-usd", name_en="cockpit-usd")
    PlanPrice.objects.create(plan=plan, interval="month", amount=3000, currency="USD", is_active=True)
    AICostDaily.objects.create(day=timezone.now().date(), user=user, plan="cockpit-usd", feature="f",
                               cost_usd=Decimal("5"))
    tile = _ai_cost()
    assert tile["margin"] == {"USD": 25.0} and tile["plans_without_margin"] == 0


@pytest.mark.django_db
def test_one_failing_check_does_not_take_the_home_page_down(monkeypatch):
    boss = _staff("cockpit-fail@example.test", superuser=True)
    monkeypatch.setattr(owner_blockers, "_checks", lambda: 1 / 0)
    r = _home(boss)
    assert r.status_code == 200 and 'data-testid="admin-home"' in r.content.decode()

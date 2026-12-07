"""P09 spec 07 task 9: cancel at period end and undo, for the subscriber or the company's billing roles."""
from datetime import timedelta
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag
from apps.employers.models import EmployerProfile, EmployerTeamMember
from apps.jobs.models import Company
from apps.payments import reconciliation as rec
from apps.payments.models import FinancialAuditLog, Plan, Refund, Subscription

pytestmark = pytest.mark.django_db
User = get_user_model()
URL = "/api/v1/payments/subscription/cancel-at-period-end/"


def _client(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


def _sub(subject_type, subject_id, days=10, **kw):
    plan = Plan.objects.get_or_create(slug="cp-pro", defaults={"name_en": "Pro", "name_ar": "برو",
                                                                "audience": "individual"})[0]
    return Subscription.objects.create(subject_type=subject_type, subject_id=str(subject_id), plan=plan,
                                       status=kw.pop("status", "active"),
                                       current_period_end=timezone.now() + timedelta(days=days), **kw)


@pytest.fixture
def team():
    company = Company.objects.create(name="Acme", slug="acme-c", industry="technology",
                                     website="https://acme.example.com", is_active=True)
    m = {}
    for role in ("owner", "admin", "recruiter"):
        u = User.objects.create_user(email=f"{role}@acme.example.com", password="x", role="employer")
        if role == "owner":
            EmployerProfile.objects.create(user=u, company=company, job_title="CEO", is_verified=True)
        EmployerTeamMember.objects.create(user=u, company=company, role=role, is_active=True, accepted_at=timezone.now())
        m[role] = u
    return company, m


def test_subscriber_cancels_and_undoes_and_each_change_is_audited_once():
    user = User.objects.create_user(email="s@example.com", password="x")
    sub = _sub("user", user.pk)
    c = _client(user)
    got = c.get(URL).json()["data"]
    assert got["cancel_at_period_end"] is False and got["uuid"] == str(sub.uuid)
    r = c.post(URL, {"cancel": True}, format="json")
    assert r.status_code == 200 and r.json()["data"]["cancel_at_period_end"] is True
    assert c.post(URL, {"cancel": True}, format="json").status_code == 200  # idempotent
    assert FinancialAuditLog.objects.filter(action="subscription.cancel_at_period_end", entity_ref=str(sub.uuid),
                                            actor=user).count() == 1
    assert c.post(URL, {"cancel": False}, format="json").json()["data"]["cancel_at_period_end"] is False
    assert FinancialAuditLog.objects.filter(action="subscription.cancel_undone").count() == 1
    sub.refresh_from_db()
    assert sub.status == "active" and sub.cancel_at_period_end is False  # access continues; nothing else changed
    assert Refund.objects.count() == 0


def test_refused_without_an_active_subscription_and_for_bad_input():
    user = User.objects.create_user(email="n@example.com", password="x")
    c = _client(user)
    r = c.post(URL, {"cancel": True}, format="json")
    assert r.status_code == 409
    _sub("user", user.pk, days=-1)  # already ended
    assert c.post(URL, {"cancel": True}, format="json").status_code == 409
    _sub("user", user.pk, status="cancelled")
    assert c.get(URL).status_code == 409
    _sub("user", user.pk)
    assert c.post(URL, {"cancel": "yes"}, format="json").status_code == 400


def test_one_user_cannot_touch_another_users_plan():
    owner = User.objects.create_user(email="o@example.com", password="x")
    sub = _sub("user", owner.pk)
    other = _client(User.objects.create_user(email="x@example.com", password="x"))
    assert other.post(URL, {"cancel": True}, format="json").status_code == 409  # they have none of their own
    sub.refresh_from_db()
    assert sub.cancel_at_period_end is False


@pytest.mark.parametrize("role,code", [("owner", 200), ("admin", 200), ("recruiter", 403)])
def test_company_plan_only_billing_roles(team, role, code):
    company, m = team
    sub = _sub("company", company.pk)
    r = _client(m[role]).post(URL, {"cancel": True, "scope": "company"}, format="json")
    assert r.status_code == code
    sub.refresh_from_db()
    assert sub.cancel_at_period_end is (code == 200)


def test_anonymous_is_refused():
    assert APIClient().post(URL, {"cancel": True}, format="json").status_code in (401, 403)


def test_the_jobs_honour_the_field(settings):
    settings.PAYMENTS_ENABLED = True
    for key in (rec.REMINDER_FLAG, rec.GRACE_FLAG):
        FeatureFlag.objects.update_or_create(key=key, defaults={"label": "x", "is_enabled": True})
    cache.clear()
    user = User.objects.create_user(email="j@example.com", password="x")
    _client(user)
    sub = _sub("user", user.pk, days=7)
    Subscription.objects.filter(pk=sub.pk).update(current_period_end=timezone.now() + timedelta(days=7, hours=-1))
    _client(user).post(URL, {"cancel": True}, format="json")
    with mock.patch("apps.emails.service.EmailService.send_email", return_value=(True, "t")) as send:
        assert rec.send_renewal_reminders() == 0  # no "renews in 7 days" mail for a cancelling plan
    send.assert_not_called()
    Subscription.objects.filter(pk=sub.pk).update(current_period_end=timezone.now() - timedelta(minutes=1))
    assert rec.process_grace() == {"grace_started": 0, "expired": 1}  # ends at the period end, no grace

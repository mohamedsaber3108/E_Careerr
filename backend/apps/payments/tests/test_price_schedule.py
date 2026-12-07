"""A price edit with an effective date: old price shows and applies until then; subscribers keep theirs until renewal."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core import approvals
from apps.core.models import AuditEvent
from apps.payments import price_schedule
from apps.payments.models import Package, Plan, PlanPrice, Subscription

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/payments/admin/pricing/"
CATALOGUE = "/api/v1/payments/catalogue/"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _client(email, role="admin"):
    u = User.objects.create_user(email=email, password=None, role=role)
    c = APIClient()
    c.force_authenticate(u)
    return c, u


@pytest.fixture
def world():
    call_command("seed_pricing_catalog", verbosity=0)
    plan = Plan.objects.get(slug="employer-starter")
    Plan.objects.filter(pk=plan.pk).update(is_public=True)
    old = PlanPrice.objects.get(plan=plan, interval="month")
    old.is_active = True
    old.save()
    Package.objects.filter(pk=old.package_id).update(price_amount=old.amount) if old.package_id else None
    c, proposer = _client("ps-proposer@example.test")
    _, second = _client("ps-second@example.test")
    return {"c": c, "second": second, "plan": plan, "old": old, "proposer": proposer}


def _propose(w, effective=None, amount=55000, **extra):
    body = {"interval": "month", "amount": amount, "reason": "new price list", **extra}
    if effective:
        body["effective_at"] = effective.isoformat()
    return w["c"].post(f"{BASE}plans/{w['plan'].uuid}/prices/", body, format="json")


def _shown(plan_slug="employer-starter"):
    data = APIClient().get(CATALOGUE + "?audience=employer").json()["data"]["plans"]
    return {p["slug"]: p for p in data}[plan_slug]["prices"]


def test_a_dated_price_waits_for_the_date_and_the_old_price_applies_until_then(world):
    when = timezone.now() + timedelta(days=10)
    r = _propose(world, when)
    assert r.status_code == 201, r.content
    price = PlanPrice.objects.get(uuid=r.json()["data"]["price"]["uuid"])
    assert price.valid_from == when and not price.is_active
    approvals.decide(approval_id=r.json()["data"]["approval_id"], approver=world["second"], approve=True)
    price.refresh_from_db()
    assert price.approved_at is not None and price.is_active is False  # approved, scheduled
    world["old"].refresh_from_db()
    assert world["old"].is_active is True and world["old"].valid_to is None  # the old price still applies
    assert [(p["interval"], p["amount"]) for p in _shown() if p["interval"] == "month"] == [("month", 49900)]
    # nothing happens before the date
    assert price_schedule.activate_due(now=when - timedelta(minutes=1)) == 0
    assert PlanPrice.objects.get(pk=price.pk).is_active is False
    # on the date it goes live, once
    PlanPrice.objects.filter(pk=price.pk).update(valid_from=timezone.now() - timedelta(minutes=1))  # the date arrives
    assert price_schedule.activate_due() == 1
    assert price_schedule.activate_due() == 0
    price.refresh_from_db()
    world["old"].refresh_from_db()
    assert price.is_active and not world["old"].is_active and world["old"].valid_to is not None
    assert [(p["interval"], p["amount"]) for p in _shown() if p["interval"] == "month"] == [("month", 55000)]
    pkg = Package.objects.get(pk=price.package_id) if price.package_id else None
    assert pkg is None or pkg.price_amount == 55000
    assert AuditEvent.objects.filter(action="pricing.price.activate_scheduled").count() == 1


def test_dual_approval_still_applies_to_a_dated_price(world):
    r = _propose(world, timezone.now() + timedelta(days=3))
    price = PlanPrice.objects.get(uuid=r.json()["data"]["price"]["uuid"])
    with pytest.raises(approvals.ApprovalError) as e:
        approvals.decide(approval_id=r.json()["data"]["approval_id"], approver=world["proposer"], approve=True)
    assert e.value.code == "self_approval_blocked"
    price.refresh_from_db()
    assert price.approved_at is None  # not approved, so the date alone never switches it on
    assert price_schedule.activate_due(now=timezone.now() + timedelta(days=30)) == 0
    assert PlanPrice.objects.get(pk=price.pk).is_active is False


def test_a_proposal_is_audited_with_its_effective_date(world):
    when = timezone.now() + timedelta(days=2)
    _propose(world, when)
    row = AuditEvent.objects.get(action="pricing.price.propose")
    assert row.after["effective_at"] == when.isoformat() and row.after["amount"] == 55000


@pytest.mark.parametrize("bad", ["soon", "2001-01-01T00:00:00Z", "2099-01-01T00:00:00Z"])
def test_effective_date_is_validated(world, bad):
    r = world["c"].post(f"{BASE}plans/{world['plan'].uuid}/prices/",
                        {"interval": "month", "amount": 1, "reason": "x", "effective_at": bad}, format="json")
    assert r.status_code == 400
    assert PlanPrice.objects.filter(plan=world["plan"], interval="month").count() == 1


def test_no_date_applies_when_approved_as_before(world):
    r = _propose(world)
    approvals.decide(approval_id=r.json()["data"]["approval_id"], approver=world["second"], approve=True)
    assert PlanPrice.objects.get(uuid=r.json()["data"]["price"]["uuid"]).is_active is True
    assert [(p["amount"]) for p in _shown() if p["interval"] == "month"] == [55000]


def test_existing_subscriptions_keep_their_price_until_renewal(world):
    u = User.objects.create_user(email="ps-sub@example.test", password=None, role="employer")
    sub = Subscription.objects.create(subject_type="user", subject_id=str(u.pk), plan=world["plan"], price=world["old"],
                                      price_version=world["old"].version, status="active")
    when = timezone.now() + timedelta(days=5)
    r = _propose(world, when, grandfather_existing=False)
    approvals.decide(approval_id=r.json()["data"]["approval_id"], approver=world["second"], approve=True)
    price_schedule.activate_due(now=when + timedelta(minutes=1))
    sub.refresh_from_db()
    assert sub.price_id == world["old"].pk and sub.price_version == world["old"].version  # untouched at activation
    assert price_schedule.renewal_price(sub).amount == 55000  # grandfathering off: the renewal moves to the new price
    # a grandfathered change keeps the subscriber on their price at renewal too
    r2 = _propose(world, timezone.now() + timedelta(days=6), amount=60000)
    approvals.decide(approval_id=r2.json()["data"]["approval_id"], approver=world["second"], approve=True)
    price_schedule.activate_due(now=timezone.now() + timedelta(days=7))
    assert price_schedule.renewal_price(sub).pk == world["old"].pk


def test_a_later_version_wins_when_two_are_due_together(world):
    first, second = timezone.now() + timedelta(days=1), timezone.now() + timedelta(days=2)
    for when, amount in ((first, 52000), (second, 53000)):
        r = _propose(world, when, amount=amount)
        approvals.decide(approval_id=r.json()["data"]["approval_id"], approver=world["second"], approve=True)
    assert price_schedule.activate_due(now=second + timedelta(hours=1)) == 2
    live = PlanPrice.objects.filter(plan=world["plan"], interval="month", is_active=True)
    assert [p.amount for p in live] == [53000]


def test_the_task_is_scheduled_and_registered():
    from config.celery import app

    entry = {v["task"]: v for v in app.conf.beat_schedule.values()}["apps.payments.price_schedule.activate_due_prices"]
    assert entry["schedule"].minute == set(range(0, 60, 5))
    assert price_schedule.activate_due_prices() == 0


# ---- two beat runs at once

def test_an_overlapping_run_does_nothing_and_the_lock_is_released(world, monkeypatch):
    when = timezone.now() + timedelta(days=1)
    r = _propose(world, when)
    approvals.decide(approval_id=r.json()["data"]["approval_id"], approver=world["second"], approve=True)
    price = PlanPrice.objects.get(uuid=r.json()["data"]["price"]["uuid"])
    PlanPrice.objects.filter(pk=price.pk).update(valid_from=timezone.now() - timedelta(minutes=1))  # due now

    inner = []
    real = price_schedule.activate_due

    def during_the_first_run(now=None):
        inner.append(price_schedule.activate_due_prices())  # a second beat run starts while the first is working
        return real(now)

    monkeypatch.setattr(price_schedule, "activate_due", during_the_first_run)
    assert price_schedule.activate_due_prices() == 1  # the first run did the work
    assert inner == [0]  # the overlapping run skipped
    assert PlanPrice.objects.get(pk=price.pk).is_active
    assert cache.get(price_schedule.LOCK_KEY) is None  # released
    assert AuditEvent.objects.filter(action="pricing.price.activate_scheduled").count() == 1


def test_the_lock_is_released_when_a_run_fails_and_never_taken_from_someone_else(monkeypatch):
    def boom(now=None):
        raise RuntimeError("db down")

    monkeypatch.setattr(price_schedule, "activate_due", boom)
    with pytest.raises(RuntimeError):
        price_schedule.activate_due_prices()
    assert cache.get(price_schedule.LOCK_KEY) is None  # the next beat can run
    # a lock that expired and was taken by another run is left alone
    def other_run_takes_over(now=None):
        cache.set(price_schedule.LOCK_KEY, "someone-else", 60)
        return 0

    monkeypatch.setattr(price_schedule, "activate_due", other_run_takes_over)
    price_schedule.activate_due_prices()
    assert cache.get(price_schedule.LOCK_KEY) == "someone-else"


def test_a_held_lock_with_a_ttl_blocks_a_run_until_it_expires(world):
    assert cache.add(price_schedule.LOCK_KEY, "other", price_schedule.LOCK_TTL)
    assert price_schedule.activate_due_prices() == 0
    assert cache.get(price_schedule.LOCK_KEY) == "other"
    assert 0 < price_schedule.LOCK_TTL <= 600

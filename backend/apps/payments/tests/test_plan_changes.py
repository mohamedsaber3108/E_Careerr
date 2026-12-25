"""Plan changes: draft, preview, cost, one-owner approval, publish, undo; what the public page then shows."""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.core import approvals, flags
from apps.core.models import ApprovalRequest, AuditEvent, FeatureFlag
from apps.payments import entitlements as ent, plan_changes, plans_v2, price_schedule, rollover, sellable
from apps.payments.admin_pricing import _Bad
from apps.payments.catalogue_views import build
from apps.payments.models import (Feature, Grant, Package, Plan, PlanChange, PlanFeature, PlanPrice, Subscription,
                                  UsageCounter)

User = get_user_model()
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _seed(settings):
    settings.STORAGES = {"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                         "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}
    cache.clear()
    Package.objects.create(name="Max", slug="individual-plus-monthly", audience="individual", price_amount=19900,
                           interval="month")
    call_command("seed_pricing_catalog", verbosity=0)
    for p in PlanPrice.objects.all():  # what the live site has today: version 1 approved
        price_schedule.approve_price(p.pk)
    PlanFeature.objects.update(source="admin")


def _on(key, on=True):
    FeatureFlag.objects.update_or_create(key=key, defaults={"label": key, "is_enabled": on})
    flags.clear_cache(key)


def _admin(email="owner@example.test"):
    u = User.objects.create_user(email=email, password=None, role="admin", is_staff=True)
    c = Client()
    c.force_login(u)
    return c, u


def _publish(change, user):
    plan_changes.request_publish(change, user=user, reason="go", confirm="publish")
    ApprovalRequest.objects.filter(pk=change.approval_id).update(created_at=timezone.now() - timedelta(minutes=11))
    done = approvals.decide(approval_id=change.approval_id, approver=user, approve=True, note="only approver")
    change.refresh_from_db()
    return done


def _cell(slug, key):
    row = PlanFeature.objects.filter(plan__slug=slug, feature__key=key).first()
    return row.value_json if row else None


def test_v2_draft_changes_nothing_until_published_then_undo_puts_everything_back():
    _, owner = _admin()
    before = {(c.plan.slug, c.feature.key): c.value_json for c in PlanFeature.objects.select_related("plan", "feature")}
    call_command("load_plans_v2", verbosity=0)
    call_command("load_plans_v2", verbosity=0)
    change = PlanChange.objects.get()
    assert _cell("individual-plus", "ai_credits") == 2500 and Plan.objects.get(slug="individual-plus").name_en == "Plus"
    assert _publish(change, owner).status == "executed"
    assert change.status == "published" and _cell("individual-plus", "ai_credits") == 2000
    assert Plan.objects.get(slug="individual-plus").name_ar == "ماكس"
    live = {(p.interval, p.currency): p.amount for p in PlanPrice.objects.filter(plan__slug="individual-plus", is_active=True)}
    assert live == {("month", "EGP"): 16900, ("year", "EGP"): 169000, ("month", "USD"): 499, ("year", "USD"): 4990}
    # checkout sells pounds: the dollar price never reached the package
    assert Package.objects.get(slug="individual-plus-monthly").price_amount == 16900
    assert plan_changes.diff(change.payload) == []

    PlanFeature.objects.filter(plan__slug="individual-pro", feature__key="cv_tailor").update(value_json=41)
    kept = plan_changes.undo(change, user=owner, reason="back")["kept"]
    assert kept == ["individual-pro.cv_tailor"]
    after = {(c.plan.slug, c.feature.key): c.value_json for c in PlanFeature.objects.select_related("plan", "feature")}
    assert {k: v for k, v in after.items() if k != ("individual-pro", "cv_tailor")} == \
        {k: v for k, v in before.items() if k != ("individual-pro", "cv_tailor")}
    assert Package.objects.get(slug="individual-plus-monthly").price_amount == 19900
    assert not PlanPrice.objects.filter(currency="USD", is_active=True).exists()
    assert Feature.objects.get(key="job_search").group == ""


def test_the_only_approver_waits_ten_minutes_and_gives_a_reason():
    _, owner = _admin()
    change = PlanChange.objects.create(title="t", payload={"plans": {"individual-plus": {"values": {"job_tracks": 3}}}})
    req = plan_changes.request_publish(change, user=owner, reason="r")
    with pytest.raises(approvals.ApprovalError) as e:
        approvals.decide(approval_id=req.pk, approver=owner, approve=True, note="x")
    assert e.value.code == "self_approval_too_early"
    ApprovalRequest.objects.filter(pk=req.pk).update(created_at=timezone.now() - timedelta(minutes=11))
    with pytest.raises(approvals.ApprovalError) as e:
        approvals.decide(approval_id=req.pk, approver=owner, approve=True, note=" ")
    assert e.value.code == "reason_required"
    assert approvals.decide(approval_id=req.pk, approver=owner, approve=True, note="only me").status == "executed"
    assert AuditEvent.objects.filter(action="approvals.approve").latest("pk").after["self_approved"] is True
    assert _cell("individual-plus", "job_tracks") == 3


def test_a_second_approver_ends_self_approval_and_mass_grants_never_allow_it():
    _, owner = _admin()
    change = PlanChange.objects.create(title="t", payload={"plans": {"individual-plus": {"values": {"job_tracks": 3}}}})
    req = plan_changes.request_publish(change, user=owner, reason="r")
    ApprovalRequest.objects.update(created_at=timezone.now() - timedelta(hours=1))
    _, other = _admin("second@example.test")
    with pytest.raises(approvals.ApprovalError) as e:
        approvals.decide(approval_id=req.pk, approver=owner, approve=True, note="x")
    assert e.value.code == "self_approval_blocked"
    assert approvals.decide(approval_id=req.pk, approver=other, approve=True).status == "executed"
    for key in ("pricing.mass_grant", "pricing.promotion_activate"):
        assert approvals.ACTIONS[key].solo_after_minutes == 0


def test_a_refused_approval_gives_the_draft_back():
    _, owner = _admin()
    _, other = _admin("second@example.test")
    change = PlanChange.objects.create(title="t", payload={"plans": {"individual-plus": {"values": {"job_tracks": 3}}}})
    req = plan_changes.request_publish(change, user=owner, reason="r")
    approvals.decide(approval_id=req.pk, approver=other, approve=False, note="no")
    assert plan_changes.refresh_status(change).status == "draft"


def test_impact_counts_people_and_cost_asks_for_a_typed_word():
    plan = Plan.objects.get(slug="individual-pro")
    f = Feature.objects.get(key="cv_tailor")
    for i, used in enumerate((30, 5)):
        Subscription.objects.create(subject_type="user", subject_id=str(900 + i), plan=plan)
        UsageCounter.objects.create(subject_type="user", subject_id=str(900 + i), feature=f,
                                    period_start=ent.period_start("month"), used=used)
    payload = plan_changes.clean({"plans": {"individual-pro": {"values": {"cv_tailor": 20, "ai_credits": 900}}}})
    assert plan_changes.impact(payload) == [{"plan": "individual-pro", "subscribers": 2, "up": ["ai_credits"],
                                             "down": ["cv_tailor"], "above_new_limit": 1}]
    v2 = {c["plan"]: c for c in plan_changes.cost_check(plan_changes.clean(plans_v2.payload()))}
    assert v2["individual-pro"]["level"] == "ok" and 25 <= v2["individual-pro"]["percent"] <= 40
    assert v2["individual-plus"]["level"] == "warn"  # a full carry-over month
    _, owner = _admin()
    big = PlanChange.objects.create(title="b", payload={"plans": {"individual-pro": {"values": {"ai_credits": 5000}}}})
    with pytest.raises(_Bad) as e:
        plan_changes.request_publish(big, user=owner, reason="r")
    assert e.value.code == "confirm_cost"
    plan_changes.request_publish(big, user=owner, reason="r", confirm="publish")


@pytest.mark.parametrize("payload", [
    {"plans": {"nope": {}}}, {"plans": {"individual-pro": {"values": {"nope": 1}}}},
    {"plans": {"individual-pro": {"values": {"cv_tailor": -5}}}},
    {"plans": {"individual-pro": {"prices": [{"interval": "month", "currency": "EGP", "amount": 0}]}}},
    {"plans": {"individual-pro": {"prices": [{"interval": "month", "currency": "INR", "amount": 5}]}}},
])
def test_bad_payloads_are_refused(payload):
    with pytest.raises(_Bad):
        plan_changes.clean(payload)


def test_admin_form_saves_only_differences_and_the_matrix_makes_a_draft():
    c, owner = _admin()
    c.post(reverse("admin:pricing_changes"), {"title": "Raise tracks"})
    change = PlanChange.objects.get()
    url = reverse("admin:pricing_change", args=[change.pk])
    page = c.get(url)
    assert page.status_code == 200
    data = {"action": "save", "title": "Raise tracks"}
    for p in page.context["plans"]:
        s = p["slug"]
        data |= {f"t__{s}__{k}": p[k] for k in ("name_en", "name_ar", "tagline_en", "tagline_ar", "benefits")}
        data |= {f"t__{s}__is_public": "on"} if p["is_public"] else {}
        data |= {x["name"]: str(x["value"]) for x in p["prices"]}
    for r in page.context["rows"]:
        data |= {f"f__{r['f'].key}__{k}": str(getattr(r["f"], k)) for k in ("label_en", "label_ar", "group", "sort")}
        data |= {x["name"]: x["text"] for x in r["cells"]}
    c.post(url, data)
    change.refresh_from_db()
    assert change.payload == {"plans": {}, "features": {}}
    c.post(url, data | {"v__individual-plus__job_tracks": "3", "p__individual-pro__month__USD": "2.99"})
    change.refresh_from_db()
    assert change.payload == {"features": {}, "plans": {
        "individual-pro": {"prices": [{"interval": "month", "currency": "USD", "amount": 299}]},
        "individual-plus": {"values": {"job_tracks": 3}}}}
    assert c.get(url).status_code == 200

    _on("plans_v2")
    plan = Plan.objects.get(slug="individual-pro")
    r = c.post(reverse("admin:pricing_matrix"), {f"c__{plan.uuid}__cv_tailor": "44", "reason": "more tailoring"})
    draft = PlanChange.objects.order_by("-pk").first()
    assert r.url == reverse("admin:pricing_change", args=[draft.pk])
    assert draft.payload["plans"] == {"individual-pro": {"values": {"cv_tailor": 44}}} and _cell("individual-pro", "cv_tailor") == 40


def test_pages_are_closed_to_staff_without_the_permission():
    u = User.objects.create_user(email="plain@example.test", password=None, is_staff=True)
    c = Client()
    c.force_login(u)
    assert c.get(reverse("admin:pricing_changes")).status_code in (302, 403)


def test_the_public_page_leaves_out_what_is_switched_off():
    _, owner = _admin()
    call_command("load_plans_v2", verbosity=0)
    _publish(PlanChange.objects.get(), owner)
    keys = lambda: {f["key"] for p in build("individual")["plans"] if p["slug"] == "individual-pro" for f in p["features"]}  # noqa: E731
    today = keys()
    assert "layout" not in build("individual") and "priority_support" not in today
    _on("plans_v2")
    shown = build("individual")
    pro = next(p for p in shown["plans"] if p["slug"] == "individual-pro")
    assert shown["layout"] == 2 and pro["highlight"] is True
    assert not keys() & {"application_desk", "daily_plan", "interview_practice_text", "voice_interviews", "coding_practice"}
    assert {"cv_tailor", "ai_credits"} <= set(pro["benefits"]) and "application_desk" not in pro["benefits"]
    assert [f["group"] for f in pro["features"] if f["key"] == "cv_tailor"] == ["cv"]
    _on("interview_practice_visible")
    _on("application_desk")
    assert {"application_desk", "interview_practice_text"} <= keys()
    FeatureFlag.objects.filter(key="application_desk").update(maturity="beta")
    assert sellable.state("application_desk") == "partial" and "application_desk" not in keys()


def test_a_switch_change_reaches_the_cached_page():
    from rest_framework.test import APIClient

    _on("plans_v2")
    Plan.objects.update(is_public=True)
    get = lambda: APIClient().get("/api/v1/payments/catalogue/?audience=individual").json()["data"]["plans"]  # noqa: E731
    has = lambda: any(f["key"] == "cv_tailor" for p in get() for f in p["features"])  # noqa: E731
    assert has()
    _on("cv_tailor", False)
    assert not has()


@pytest.mark.parametrize("plan,used,carried,cap,want", [
    (2000, 500, 0, 1000, 1000), (2000, 1500, 0, 1000, 500), (2000, 1500, 1000, 1000, 1000),
    (2000, 3200, 1000, 1000, 0), (-1, 5, 0, 1000, 0), (800, 0, 0, 0, 0)])
def test_carry(plan, used, carried, cap, want):
    assert rollover.carry(plan, used, carried, cap) == want


def test_rollover_gives_one_grant_a_month_that_ends_with_it():
    plan = Plan.objects.get(slug="individual-plus")
    user = User.objects.create_user(email="max@example.test", password=None)
    sub = Subscription.objects.create(subject_type="user", subject_id=str(user.pk), plan=plan)
    today = timezone.localdate()
    Subscription.objects.filter(pk=sub.pk).update(created_at=timezone.now() - timedelta(days=70))
    credits = Feature.objects.get(key="ai_credits")
    PlanFeature.objects.filter(plan=plan, feature__key="credits_rollover").update(value_json=1000)
    last = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    UsageCounter.objects.create(subject_type="user", subject_id=str(user.pk), feature=credits, period_start=last, used=2100)
    assert rollover.run(today) == 0  # switch off
    _on("credits_rollover")
    assert rollover.run(today) == 1 and rollover.run(today) == 0
    g = Grant.objects.get()
    assert g.payload_json["amount"] == 400 and g.expires_at.date() >= (today.replace(day=1) + timedelta(days=27))
    assert ent.resolve(user, "ai_credits").value == 2900
    assert rollover._month_end(date(2026, 12, 1)).date() == date(2027, 1, 1)


def test_the_token_command_is_read_only_and_prints(capsys):
    call_command("print_ai_token_averages")
    assert "assumed" in capsys.readouterr().out
    assert plan_changes.usd_per_credit() == (Decimal("0.0006"), False)


def test_a_search_pass_gives_the_plan_for_its_days_and_cannot_be_sold_without_a_price():
    from apps.payments.catalogue_admin import _execute_activate
    from apps.payments.models import AddonPurchase

    pkg = Package.objects.get(slug="addon-search-pass-7")
    assert pkg.is_active is False and pkg.price_amount == 0
    with pytest.raises(ValueError):
        _execute_activate(type("R", (), {"payload": {"model": "addon", "uuid": str(pkg.uuid)}}))
    user = User.objects.create_user(email="pass@example.test", password=None)
    assert ent.plan_for(ent.subject_of(user)).slug == "individual-free"
    buy = AddonPurchase.objects.create(subject_type="user", subject_id=str(user.pk), package=pkg,
                                       grants_json=pkg.addon_spec.grants_json,
                                       expires_at=timezone.now() + timedelta(days=7))
    assert ent.plan_for(ent.subject_of(user)).slug == "individual-pro"
    assert ent.resolve(user, "ai_credits").value == 800
    Subscription.objects.create(subject_type="user", subject_id=str(user.pk), plan=Plan.objects.get(slug="individual-plus"))
    assert ent.plan_for(ent.subject_of(user)).slug == "individual-plus"
    AddonPurchase.objects.filter(pk=buy.pk).update(expires_at=timezone.now())
    Subscription.objects.all().delete()
    assert ent.plan_for(ent.subject_of(user)).slug == "individual-free"

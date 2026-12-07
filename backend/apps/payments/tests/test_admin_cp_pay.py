"""Django admin control plane, payments area (task pay): models, pages, approvals, refunds, read-only records."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.contrib import admin
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.core import approvals
from apps.core.models import ApprovalRequest, AdminRoleAssignment, AuditEvent
from apps.payments import admin_pages, analytics, services
from apps.payments.models import (
    AddonPurchase, AddonSpec, Bundle, BundleItem, Coupon, CouponRedemption, Feature, Invoice, InvoiceItem, Order,
    Package, Payment, PaymentAttempt, Plan, PlanFeature, PlanPrice, PricingSetting, Promotion, PromotionRedemption,
    Referral, ReferralCode, Refund, RefundRequest, StudentVerification, Subscription, UsageCounter, WebhookEvent,
)

pytestmark = pytest.mark.django_db
User = get_user_model()
PW = "Str0ng-pass-123!"


@pytest.fixture(autouse=True)
def _plain_static(settings):
    """The hashed static manifest does not exist in a test run; admin pages resolve the brand images through it."""
    settings.STORAGES = {**settings.STORAGES, "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}


def _staff(email, role="admin", extra_roles=()):
    u = User.objects.create_user(email=email, password=PW, role=role)
    u.is_staff = True
    u.save(update_fields=["is_staff"])
    for r in extra_roles:
        AdminRoleAssignment.objects.create(user=u, role=r)
    return u


def _client(user):
    c = Client()
    c.force_login(user)
    return c


@pytest.fixture
def admin1():
    return _staff("pay-admin1@example.com")


@pytest.fixture
def admin2():
    return _staff("pay-admin2@example.com")


@pytest.fixture
def outsider():
    """Staff who may open the admin but holds no finance or pricing code."""
    return _staff("pay-outsider@example.com", role="user", extra_roles=("tech_operator",))


@pytest.fixture
def finance_only():
    """Finance Operator + admin access: finance.view and finance.manage, but not pricing.manage."""
    return _staff("pay-fin@example.com", role="user", extra_roles=("finance_operator", "tech_operator"))


def _paid(tag="a", amount=10000):
    user = User.objects.create_user(email=f"buyer-{tag}@example.com", password="x")
    pkg = Package.objects.create(name=f"Pro {tag}", slug=f"pkg-{tag}", price_amount=amount, interval="month")
    plan = Plan.objects.create(slug=f"plan-{tag}", name_en="Pro", audience="individual")
    PlanPrice.objects.create(plan=plan, package=pkg, interval="month", amount=amount, version=1, is_active=True)
    order = services.create_order(user=user, package=pkg)
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP", provider="",
                                 provider_reference=f"gw-{tag}", status="pending")
    services.mark_order_paid(order=order, payment=pay)
    pay.refresh_from_db()
    order.refresh_from_db()
    return user, order, pay


# ── every model: changelist, search, filter ───────────────────────────────────

MODELS = [Plan, PlanPrice, Package, Coupon, CouponRedemption, Promotion, PromotionRedemption, Bundle, BundleItem,
          AddonSpec, PricingSetting, ReferralCode, Referral, RefundRequest, Subscription, InvoiceItem, AddonPurchase,
          StudentVerification, UsageCounter, WebhookEvent, Order, Payment, PaymentAttempt, Invoice, Refund]


def _name(m):
    return f"{m._meta.app_label}_{m._meta.model_name}"


@pytest.mark.parametrize("model", MODELS, ids=lambda m: m.__name__)
def test_changelist_search_and_filter_200_for_admin(admin1, model):
    c = _client(admin1)
    url = reverse(f"admin:{_name(model)}_changelist")
    assert c.get(url).status_code == 200
    assert c.get(url, {"q": "zzz"}).status_code == 200
    ma = admin.site._registry[model]
    flt = [f for f in ma.list_filter if isinstance(f, str)][:1]
    if flt:
        assert c.get(url, {f"{flt[0]}__exact": "1"}).status_code in (200, 302)


@pytest.mark.parametrize("model", MODELS, ids=lambda m: m.__name__)
def test_changelist_refused_without_the_role_code(outsider, model):
    r = _client(outsider).get(reverse(f"admin:{_name(model)}_changelist"))
    assert r.status_code in (302, 403)


def test_core_subscription_tables_are_registered():
    from apps.core.models import CompanySubscription, SubscriptionPlan, UserSubscription

    for m in (SubscriptionPlan, UserSubscription, CompanySubscription):
        assert admin.site.is_registered(m)


# ── add forms render ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("model", [Plan, PlanPrice, Package, Coupon, Promotion, Bundle, AddonSpec, PricingSetting],
                         ids=lambda m: m.__name__)
def test_add_form_200(admin1, model):
    assert _client(admin1).get(reverse(f"admin:{_name(model)}_add")).status_code == 200


def test_finance_only_cannot_add_pricing_rows(finance_only):
    c = _client(finance_only)
    assert c.get(reverse("admin:payments_coupon_add")).status_code in (302, 403)
    assert c.get(reverse("admin:payments_plan_changelist")).status_code in (302, 403)


# ── plans, clone, private company plan (07-3.1) ───────────────────────────────

def test_clone_plan_action_copies_matrix_private_and_audits(admin1):
    plan = Plan.objects.create(slug="pro", name_en="Pro", audience="individual", is_public=True)
    feat = Feature.objects.create(key="cv_slots", type="limit", label_en="CV slots")
    PlanFeature.objects.create(plan=plan, feature=feat, value_json=5)
    PlanPrice.objects.create(plan=plan, interval="month", amount=9900, version=1, is_active=True)
    r = _client(admin1).post(reverse("admin:payments_plan_changelist"),
                             {"action": "clone_plans", ACTION_CHECKBOX_NAME: [plan.pk]}, follow=True)
    assert r.status_code == 200
    copy = Plan.objects.get(slug="pro-copy")
    assert copy.is_public is False and copy.admin_edited is True
    assert list(copy.plan_features.values_list("value_json", flat=True)) == [5]
    assert copy.prices.count() == 0  # no price is copied
    assert AuditEvent.objects.filter(action="admin.action:clone_plans", actor=admin1).exists()


def test_plan_for_one_company_is_private_and_custom(admin1):
    from apps.jobs.models import Company

    company = Company.objects.create(name="Acme", slug="acme")
    data = {"slug": "acme-deal", "name_en": "Acme deal", "name_ar": "", "audience": "employer", "is_public": "on",
            "company": company.pk, "sort": 0, "is_active": "on", "prices-TOTAL_FORMS": 0, "prices-INITIAL_FORMS": 0,
            "prices-MIN_NUM_FORMS": 0, "prices-MAX_NUM_FORMS": 1000, "_save": "Save"}
    c = _client(admin1)
    r = c.post(reverse("admin:payments_plan_add"), data)
    # public without an approved price is refused by the form
    assert r.status_code == 200 and not Plan.objects.filter(slug="acme-deal").exists()
    data.pop("is_public")
    assert c.post(reverse("admin:payments_plan_add"), data).status_code == 302
    plan = Plan.objects.get(slug="acme-deal")
    assert plan.is_custom and not plan.is_public and plan.company_id == company.pk and plan.admin_edited


# ── price versions with dual approval (07-3.2, 07-3.4) ────────────────────────

def test_new_price_is_an_inactive_version_until_a_second_person_approves(admin1, admin2):
    plan = Plan.objects.create(slug="pro", name_en="Pro", audience="individual")
    pkg = Package.objects.create(name="Pro", slug="pro-m", price_amount=9900, interval="month")
    live = PlanPrice.objects.create(plan=plan, package=pkg, interval="month", amount=9900, version=1, is_active=True)
    c = _client(admin1)
    data = {"plan": plan.pk, "package": pkg.pk, "interval": "month", "amount": 12900, "currency": "EGP",
            "grandfather_existing": "on", "reason": "yearly review", "_save": "Save"}
    assert c.post(reverse("admin:payments_planprice_add"), data).status_code == 302
    new = PlanPrice.objects.get(plan=plan, version=2)
    assert new.is_active is False and new.amount == 12900 and new.created_by_id == admin1.pk
    live.refresh_from_db()
    assert live.is_active and live.amount == 9900  # subscribers keep the live price
    req = ApprovalRequest.objects.get(action="pricing.price_activate", payload__price_id=new.pk)
    assert AuditEvent.objects.filter(action="pricing.price.propose", actor=admin1).exists()
    with pytest.raises(approvals.ApprovalError):  # the requester cannot approve their own request
        approvals.decide(approval_id=req.pk, approver=admin1, approve=True)
    approvals.decide(approval_id=req.pk, approver=admin2, approve=True)
    new.refresh_from_db(); live.refresh_from_db(); pkg.refresh_from_db()
    assert new.is_active and not live.is_active and pkg.price_amount == 12900


def test_editing_a_price_row_makes_a_new_version_and_keeps_the_old_row(admin1):
    plan = Plan.objects.create(slug="pro", name_en="Pro", audience="individual")
    old = PlanPrice.objects.create(plan=plan, interval="year", amount=50000, version=1, is_active=True)
    data = {"plan": plan.pk, "package": "", "interval": "year", "amount": 60000, "currency": "EGP", "reason": "raise",
            "grandfather_existing": "on", "_save": "Save"}
    assert _client(admin1).post(reverse("admin:payments_planprice_change", args=[old.pk]), data).status_code == 302
    old.refresh_from_db()
    assert old.amount == 50000 and old.is_active
    assert PlanPrice.objects.filter(plan=plan, interval="year", version=2, amount=60000, is_active=False).exists()


def test_price_row_cannot_be_deleted(admin1):
    plan = Plan.objects.create(slug="pro", name_en="Pro", audience="individual")
    p = PlanPrice.objects.create(plan=plan, interval="month", amount=100, version=1)
    assert _client(admin1).post(reverse("admin:payments_planprice_delete", args=[p.pk]), {"post": "yes"}).status_code == 403
    assert PlanPrice.objects.filter(pk=p.pk).exists()


def test_package_price_changes_only_through_approval(admin1, admin2):
    pkg = Package.objects.create(name="Pro", slug="pro-m", price_amount=9900, interval="month")
    data = {"name": "Pro", "slug": "pro-m", "description": "", "audience": "employer", "platform_code": "C",
            "currency": "EGP", "interval": "month", "entitlement_plan": "", "is_active": "on", "new_price_amount": 1,
            "price_reason": "test", "_save": "Save"}
    assert _client(admin1).post(reverse("admin:payments_package_change", args=[pkg.pk]), data).status_code == 302
    pkg.refresh_from_db()
    assert pkg.price_amount == 9900
    req = ApprovalRequest.objects.get(action="pricing.package_price")
    approvals.decide(approval_id=req.pk, approver=admin2, approve=True)
    pkg.refresh_from_db()
    assert pkg.price_amount == 1


def test_new_package_starts_switched_off_when_it_asks_for_a_price(admin1):
    data = {"name": "New", "slug": "new-pkg", "description": "", "audience": "employer", "platform_code": "C",
            "currency": "EGP", "interval": "month", "entitlement_plan": "", "is_active": "on", "new_price_amount": 5000,
            "price_reason": "launch", "_save": "Save"}
    assert _client(admin1).post(reverse("admin:payments_package_add"), data).status_code == 302
    pkg = Package.objects.get(slug="new-pkg")
    assert pkg.is_active is False and pkg.price_amount == 0


def test_clone_package_starts_off(admin1):
    pkg = Package.objects.create(name="Pro", slug="pro-m", price_amount=9900, is_active=True)
    _client(admin1).post(reverse("admin:payments_package_changelist"),
                         {"action": "clone_packages", ACTION_CHECKBOX_NAME: [pkg.pk]})
    assert Package.objects.get(slug="pro-m-copy").is_active is False


# ── coupons, promotions, bundles (07-4.1 to 07-4.3) ───────────────────────────

def _coupon_data(**over):
    d = {"code": "save10", "discount_type": "percent", "value": 10, "active": "on", "max_redemptions": 0,
         "per_user_limit": 0, "min_amount": 0, "audience": "", "_save": "Save"}
    d.update(over)
    return d


def test_new_coupon_stays_off_and_asks_a_second_approver(admin1, admin2):
    c = _client(admin1)
    assert c.post(reverse("admin:payments_coupon_add"), _coupon_data()).status_code == 302
    coupon = Coupon.objects.get(code="SAVE10")
    assert coupon.active is False
    req = ApprovalRequest.objects.get(action="pricing.promotion_activate", payload__uuid=str(coupon.uuid))
    approvals.decide(approval_id=req.pk, approver=admin2, approve=True)
    coupon.refresh_from_db()
    assert coupon.active is True


def test_coupon_above_the_discount_cap_cannot_be_switched_on(admin1):
    PricingSetting.objects.create(key="max_discount_percent", value_json={"percent": 30})
    r = _client(admin1).post(reverse("admin:payments_coupon_add"), _coupon_data(code="BIG", value=60))
    assert r.status_code == 200 and not Coupon.objects.filter(code="BIG").exists()


def test_coupon_change_page_shows_final_price_per_package(admin1):
    Package.objects.create(name="Pro Monthly", slug="pro-m", price_amount=10000, is_active=True)
    coupon = Coupon.objects.create(code="TEN", discount_type="percent", value=10)
    r = _client(admin1).get(reverse("admin:payments_coupon_change", args=[coupon.pk]))
    body = r.content.decode()
    assert r.status_code == 200 and "Pro Monthly" in body and "90.00 EGP" in body


def test_coupon_actions_off_and_ask_to_switch_on(admin1):
    coupon = Coupon.objects.create(code="LIVE", discount_type="fixed", value=500, active=True)
    off = Coupon.objects.create(code="OFF", discount_type="fixed", value=500, active=False)
    c = _client(admin1)
    c.post(reverse("admin:payments_coupon_changelist"), {"action": "deactivate_coupons", ACTION_CHECKBOX_NAME: [coupon.pk]})
    coupon.refresh_from_db()
    assert coupon.active is False
    c.post(reverse("admin:payments_coupon_changelist"),
           {"action": "request_activation_coupons", ACTION_CHECKBOX_NAME: [off.pk]})
    assert ApprovalRequest.objects.filter(action="pricing.promotion_activate", payload__uuid=str(off.uuid)).exists()
    off.refresh_from_db()
    assert off.active is False


def test_promotion_budget_cap_and_activation_by_approval(admin1, admin2):
    c = _client(admin1)
    data = {"code": "spring", "kind": "percent", "value": 20, "is_active": "on", "plan": "", "audience": "", "months": 0,
            "requires": "", "addon_slug": "", "max_redemptions": 0, "per_user_limit": 1, "budget_cap": 100000,
            "_save": "Save"}
    assert c.post(reverse("admin:payments_promotion_add"), data).status_code == 302
    promo = Promotion.objects.get(code="SPRING")
    assert promo.is_active is False and promo.budget_cap == 100000
    page = c.get(reverse("admin:payments_promotion_change", args=[promo.pk]))
    assert page.status_code == 200
    req = ApprovalRequest.objects.get(action="pricing.promotion_activate", payload__uuid=str(promo.uuid))
    approvals.decide(approval_id=req.pk, approver=admin2, approve=True)
    promo.refresh_from_db()
    assert promo.is_active


def test_trial_promotion_needs_plan_and_days(admin1):
    data = {"code": "trial7", "kind": "trial", "value": 0, "plan": "", "audience": "", "months": 0, "requires": "",
            "addon_slug": "", "max_redemptions": 0, "per_user_limit": 1, "budget_cap": 0, "_save": "Save"}
    r = _client(admin1).post(reverse("admin:payments_promotion_add"), data)
    assert r.status_code == 200 and not Promotion.objects.filter(code="TRIAL7").exists()


def test_bundle_with_items_form_and_empty_bundle_stays_off(admin1):
    pkg = Package.objects.create(name="A", slug="a", price_amount=100)
    data = {"slug": "combo", "name_en": "Combo", "name_ar": "", "price_amount": 150, "currency": "EGP",
            "is_active": "on", "items-TOTAL_FORMS": 1, "items-INITIAL_FORMS": 0, "items-MIN_NUM_FORMS": 0,
            "items-MAX_NUM_FORMS": 1000, "items-0-package": pkg.pk, "items-0-quantity": 1, "_save": "Save"}
    c = _client(admin1)
    assert c.post(reverse("admin:payments_bundle_add"), data).status_code == 302
    assert Bundle.objects.get(slug="combo").is_active and BundleItem.objects.filter(bundle__slug="combo").count() == 1
    empty = dict(data, slug="empty", **{"items-TOTAL_FORMS": 0})
    empty.pop("items-0-package"); empty.pop("items-0-quantity")
    assert c.post(reverse("admin:payments_bundle_add"), empty).status_code == 302
    assert Bundle.objects.get(slug="empty").is_active is False


def test_addon_spec_rejects_unknown_feature(admin1):
    pkg = Package.objects.create(name="Add", slug="add", price_amount=100)
    r = _client(admin1).post(reverse("admin:payments_addonspec_add"),
                             {"package": pkg.pk, "grants_json": '{"nope": 3}', "duration_days": 30, "name_ar": "",
                              "_save": "Save"})
    assert r.status_code == 200 and not AddonSpec.objects.filter(package=pkg).exists()


# ── pricing settings and the referral program ─────────────────────────────────

def test_pricing_setting_validation_and_referral_needs_approval(admin1, admin2):
    Plan.objects.create(slug="individual-pro", name_en="Pro", audience="individual")
    c = _client(admin1)
    bad = c.post(reverse("admin:payments_pricingsetting_add"), {"key": "vat", "value_json": '{"rate_percent": 500}',
                                                                  "_save": "Save"})
    PricingSetting.objects.update_or_create(key="vat", defaults={"value_json": {"rate_percent": 14}})
    c.post(reverse("admin:payments_pricingsetting_change", args=[PricingSetting.objects.get(key="vat").pk]),
           {"value_json": '{"rate_percent": 500}', "_save": "Save"})
    assert PricingSetting.objects.get(key="vat").value_json["rate_percent"] == 14
    ok = c.post(reverse("admin:payments_pricingsetting_add"),
                {"key": "referral_program", "value_json": '{"enabled": true}', "_save": "Save"})
    assert ok.status_code == 302
    row = PricingSetting.objects.get(key="referral_program")
    assert row.value_json["enabled"] is False and row.updated_by_id == admin1.pk
    req = ApprovalRequest.objects.get(action="pricing.promotion_activate", payload__model="referral")
    approvals.decide(approval_id=req.pk, approver=admin2, approve=True)
    row.refresh_from_db()
    assert row.value_json["enabled"] is True


# ── student verification, referrals, trials (07-4.4) ──────────────────────────

def test_student_verification_decide_actions(admin1):
    u = User.objects.create_user(email="stu@example.com", password="x")
    v = StudentVerification.objects.create(user=u, institution="Cairo University")
    c = _client(admin1)
    assert c.get(reverse("admin:payments_studentverification_changelist")).status_code == 200
    c.post(reverse("admin:payments_studentverification_changelist"),
           {"action": "approve_students", ACTION_CHECKBOX_NAME: [v.pk]})
    v.refresh_from_db()
    assert v.status == "approved" and v.decided_by_id == admin1.pk and v.expires_at
    assert AuditEvent.objects.filter(action="admin.action:approve_students").exists()


def test_student_verification_record_is_read_only(admin1):
    u = User.objects.create_user(email="stu2@example.com", password="x")
    v = StudentVerification.objects.create(user=u, institution="AUC")
    r = _client(admin1).post(reverse("admin:payments_studentverification_change", args=[v.pk]),
                             {"institution": "Changed", "status": "approved"})
    v.refresh_from_db()
    assert v.institution == "AUC" and v.status == "pending"


def test_referral_reject_action_and_trial_expiry_action(admin1):
    a = User.objects.create_user(email="ref-a@example.com", password="x")
    b = User.objects.create_user(email="ref-b@example.com", password="x")
    ref = Referral.objects.create(referrer=a, referee=b)
    plan = Plan.objects.create(slug="pro", name_en="Pro", audience="individual")
    sub = Subscription.objects.create(subject_type="user", subject_id=str(a.pk), plan=plan, status="trial",
                                      current_period_end=timezone.now() - timedelta(days=1))
    c = _client(admin1)
    c.post(reverse("admin:payments_referral_changelist"), {"action": "reject_referrals", ACTION_CHECKBOX_NAME: [ref.pk]})
    c.post(reverse("admin:payments_subscription_changelist"), {"action": "expire_due_trials", ACTION_CHECKBOX_NAME: [sub.pk]})
    ref.refresh_from_db(); sub.refresh_from_db()
    assert ref.status == "rejected" and sub.status == "expired"


# ── transaction centre (07-6.1) ───────────────────────────────────────────────

def test_search_finds_a_transaction_by_every_kind_of_id(admin1):
    _user, order, pay = _paid("t1")
    inv = Invoice.objects.create(order=order, total=order.total)
    att = PaymentAttempt.objects.create(payment=pay, provider="stripe", succeeded=True)
    for q in (order.reference, pay.reference, pay.provider_reference, inv.reference, str(att.uuid), str(pay.uuid)):
        assert admin_pages.resolve_references(q) and admin_pages.resolve_references(q)[0] in (order.reference, pay.reference), q
    assert admin_pages.resolve_references("no-such-id") == []
    c = _client(admin1)
    r = c.get(reverse("admin:payments_transactions"), {"q": pay.provider_reference})
    body = r.content.decode()
    assert r.status_code == 200 and pay.reference in body and "Timeline" in body
    assert c.get(reverse("admin:payments_transactions"), {"q": "nothing"}).status_code == 200
    assert c.get(reverse("admin:payments_transactions")).status_code == 200


def test_refund_is_a_request_decided_by_a_different_person(admin1, admin2):
    _user, _order, pay = _paid("t2")
    c1, c2 = _client(admin1), _client(admin2)
    url = reverse("admin:payments_transactions")
    r = c1.post(url, {"action": "request_refund", "payment_reference": pay.reference, "amount": "25.00",
                      "reason": "customer asked", "q": pay.reference}, follow=True)
    assert r.status_code == 200
    req = RefundRequest.objects.get(payment=pay)
    assert req.amount == 2500 and req.status == "pending" and req.requested_by_id == admin1.pk
    assert not Refund.objects.filter(payment=pay).exists()  # nothing moved yet
    # the requester cannot approve it
    c1.post(url, {"action": "decide_refund", "reference": req.reference, "decision": "approve", "q": ""})
    req.refresh_from_db()
    assert req.status == "pending" and not Refund.objects.filter(payment=pay).exists()
    c1.post(reverse("admin:payments_refundrequest_changelist"),
            {"action": "approve_requests", ACTION_CHECKBOX_NAME: [req.pk]})
    req.refresh_from_db()
    assert req.status == "pending"
    # a different person can
    c2.post(url, {"action": "decide_refund", "reference": req.reference, "decision": "approve", "q": ""})
    req.refresh_from_db()
    assert req.status == "approved" and req.approved_by_id == admin2.pk
    assert Refund.objects.get(payment=pay).amount == 2500
    assert AuditEvent.objects.filter(action="finance.refund_request.approve", actor=admin2).exists()


def test_refund_reject_through_the_list_action(admin1, admin2):
    _user, _order, pay = _paid("t3")
    req = services.request_refund(requester=admin1, payment=pay, reason="x")
    _client(admin2).post(reverse("admin:payments_refundrequest_changelist"),
                         {"action": "reject_requests", ACTION_CHECKBOX_NAME: [req.pk]})
    req.refresh_from_db()
    assert req.status == "rejected" and not Refund.objects.filter(payment=pay).exists()


def test_viewer_without_finance_manage_cannot_post_on_the_centre(outsider):
    assert _client(outsider).get(reverse("admin:payments_transactions")).status_code in (302, 403)


def test_finance_operator_sees_the_pages(finance_only):
    c = _client(finance_only)
    for name in ("payments_transactions", "payments_finance", "payments_reconciliation"):
        assert c.get(reverse(f"admin:{name}")).status_code == 200


# ── finance overview and reconciliation (07-6.2, 07-5.5) ──────────────────────

def test_finance_overview_numbers_come_from_real_rows(admin1):
    _paid("f1", amount=10000)
    r = _client(admin1).get(reverse("admin:payments_finance"), {"days": 30})
    body = r.content.decode()
    assert r.status_code == 200
    assert r.context["m"]["revenue"]["gross"] == 10000 and "100.00 EGP" in body
    assert [s["stage"] for s in r.context["funnel"]][-1] == "paid"
    assert _client(admin1).get(reverse("admin:payments_finance"), {"days": "x", "currency": "XXX"}).status_code == 200


def test_reconciliation_page_lists_a_mismatch_and_exports_csv(admin1):
    _user, order, _pay = _paid("r1")
    Subscription.objects.filter(order=order).delete()  # paid, nothing granted
    c = _client(admin1)
    r = c.get(reverse("admin:payments_reconciliation"))
    assert r.status_code == 200 and "paid_no_grant" in r.content.decode() and order.reference in r.content.decode()
    csv_r = c.get(reverse("admin:payments_reconciliation"), {"export": "csv"})
    assert csv_r.status_code == 200 and csv_r["Content-Type"].startswith("text/csv") and order.reference in csv_r.content.decode()
    assert AuditEvent.objects.filter(action="admin.export", target="payments.Reconciliation").exists()


def test_pages_refused_without_the_role_code(outsider):
    c = _client(outsider)
    for name in ("payments_transactions", "payments_finance", "payments_reconciliation"):
        assert c.get(reverse(f"admin:{name}")).status_code in (302, 403)


def test_sidebar_has_the_payments_pages(admin1):
    from apps.core.admin_upgrade import sidebar_navigation
    from django.test import RequestFactory

    rf = RequestFactory().get("/admin/")
    rf.user = admin1
    rf.session = {}
    titles = [i["title"] for g in sidebar_navigation(rf) for i in g["items"]]
    assert any("Finance overview" in str(t) for t in titles) and any("Transaction centre" in str(t) for t in titles)


# ── read-only records and secrets ─────────────────────────────────────────────

def test_payment_records_refuse_writes(admin1):
    _user, order, pay = _paid("ro")
    c = _client(admin1)
    assert c.get(reverse("admin:payments_payment_add")).status_code == 403
    assert c.get(reverse("admin:payments_order_add")).status_code == 403
    assert c.post(reverse("admin:payments_payment_delete", args=[pay.pk]), {"post": "yes"}).status_code == 403
    assert Payment.objects.filter(pk=pay.pk).exists()
    assert c.get(reverse("admin:payments_refundrequest_add")).status_code == 403
    assert c.get(reverse("admin:payments_subscription_add")).status_code == 403
    assert c.get(reverse("admin:payments_webhookevent_add")).status_code == 403


def test_webhook_events_are_listed_read_only_and_payload_is_hidden(admin1):
    ev = WebhookEvent.objects.create(provider="mpgs", provider_event_id="evt1", event_type="payment.paid",
                                     payload={"successIndicator": "SECRET-INDICATOR-123"}, signature_valid=True)
    c = _client(admin1)
    lst = c.get(reverse("admin:payments_webhookevent_changelist"))
    page = c.get(reverse("admin:payments_webhookevent_change", args=[ev.pk]))
    assert lst.status_code == 200 and "evt1" in lst.content.decode()
    assert page.status_code == 200 and "SECRET-INDICATOR-123" not in page.content.decode()
    assert "SECRET-INDICATOR-123" not in lst.content.decode()
    assert c.post(reverse("admin:payments_webhookevent_change", args=[ev.pk]), {"event_type": "x"}).status_code in (302, 403)
    ev.refresh_from_db()
    assert ev.event_type == "payment.paid"


def test_payment_attempt_payload_is_never_shown(admin1):
    _user, _order, pay = _paid("sec")
    att = PaymentAttempt.objects.create(payment=pay, provider="mpgs", request_payload={"k": "REQ-SECRET-9"},
                                        response_payload={"successIndicator": "RESP-SECRET-9"})
    page = _client(admin1).get(reverse("admin:payments_paymentattempt_change", args=[att.pk]))
    assert page.status_code == 200
    assert "REQ-SECRET-9" not in page.content.decode() and "RESP-SECRET-9" not in page.content.decode()


def test_admin_write_leaves_an_audit_row(admin1):
    before = AuditEvent.objects.filter(action="admin.add").count()
    _client(admin1).post(reverse("admin:payments_coupon_add"), _coupon_data(code="AUD1"))
    assert AuditEvent.objects.filter(action="admin.add").count() == before + 1

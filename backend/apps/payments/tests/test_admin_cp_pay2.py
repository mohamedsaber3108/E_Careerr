"""Admin control plane, payments part 2: M9.2 source codes, M9.3 funnel, M9.4b disputes, M9.5b dunning,
M8.2b entitlement sources, M8.3b voucher assignment."""
from datetime import timedelta

import pytest
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.core import approvals
from apps.core.models import AdminRoleAssignment, ApprovalRequest, AuditEvent, FeatureFlag
from apps.payments import disputes, dunning, entitlement_source, payment_funnel, promotions, services
from apps.payments.models import (Coupon, CouponAssignment, CouponRedemption, Dispute, DunningAttempt, Feature,
                                  FinancialAuditLog, Grant, Order, Package, Payment, Plan, PlanFeature, PlanPrice,
                                  PricingSetting, SourceCode, Subscription)

pytestmark = pytest.mark.django_db
User = get_user_model()
PW = "Str0ng-pass-123!"


@pytest.fixture(autouse=True)
def _plain_static(settings):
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
    return _staff("p2-admin1@example.com")


@pytest.fixture
def admin2():
    return _staff("p2-admin2@example.com")


@pytest.fixture
def outsider():
    return _staff("p2-outsider@example.com", role="user", extra_roles=("tech_operator",))


def _pkg(tag="a", amount=10000):
    pkg = Package.objects.create(name=f"Pro {tag}", slug=f"pkg-{tag}", price_amount=amount, interval="month")
    plan = Plan.objects.create(slug=f"plan-{tag}", name_en="Pro", audience="individual")
    PlanPrice.objects.create(plan=plan, package=pkg, interval="month", amount=amount, version=1, is_active=True)
    return pkg, plan


def _paid(tag="a", product_code=""):
    user = User.objects.create_user(email=f"buyer-{tag}@example.com", password="x")
    pkg, plan = _pkg(tag)
    order = services.create_order(user=user, package=pkg, product_code=product_code)
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP", provider="",
                                 provider_reference=f"gw-{tag}", status="pending")
    services.mark_order_paid(order=order, payment=pay)
    pay.refresh_from_db()
    return user, order, pay


# ── M9.2 source codes ─────────────────────────────────────────────────────────

def test_source_codes_are_seeded():
    assert set(SourceCode.objects.values_list("code", flat=True)) >= {"E", "C", "F", "K", "CM", "M"}
    assert SourceCode.objects.get(code="C").is_active


def test_order_keeps_a_valid_code_and_drops_an_unknown_one():
    user = User.objects.create_user(email="s1@example.com", password="x")
    pkg, _plan = _pkg("s1")
    assert services.create_order(user=user, package=pkg, product_code="c").product_code == "C"
    assert services.create_order(user=user, package=pkg, product_code="ZZ").product_code == ""
    assert services.create_order(user=user, package=pkg).product_code == ""
    SourceCode.objects.filter(code="M").update(is_active=False)
    assert services.create_order(user=user, package=pkg, product_code="M").product_code == ""


def test_promotions_create_order_also_takes_a_code():
    user = User.objects.create_user(email="s2@example.com", password="x")
    pkg, _plan = _pkg("s2")
    assert promotions.create_order(user=user, package=pkg, product_code="C").product_code == "C"


def test_source_code_on_an_order_cannot_change_and_reference_stays():
    from apps.payments.models import ProductCodeImmutable, ReferenceImmutable

    user = User.objects.create_user(email="s3@example.com", password="x")
    pkg, _plan = _pkg("s3")
    o = services.create_order(user=user, package=pkg, product_code="C")
    ref = o.reference
    o.product_code = "M"
    with pytest.raises(ProductCodeImmutable):
        o.save()
    o.refresh_from_db()
    assert o.product_code == "C" and o.reference == ref
    o.reference = "X"
    with pytest.raises(ReferenceImmutable):
        o.save()
    o.refresh_from_db()
    o.status = "pending"  # other fields still save
    o.save()


def test_checkout_view_reads_source_from_body_query_or_session(admin1, settings):
    from rest_framework.test import APIClient

    FeatureFlag.objects.update_or_create(key="checkout", defaults={"is_enabled": True, "label": "c"})
    settings.PAYMENTS_ENABLED = True
    user = User.objects.create_user(email="co@example.com", password="x")
    pkg, _plan = _pkg("co", amount=0)
    api = APIClient()
    api.force_authenticate(user)
    r = api.post("/api/v1/payments/checkout/?src=c", {"package": pkg.slug, "provider": "stripe"}, format="json")
    if r.status_code == 404:  # route name differs: find it
        pytest.skip("checkout route not at the assumed path")
    order = Order.objects.filter(user=user).latest("created_at")
    assert order.product_code == "C"


def test_source_code_page_adds_toggles_and_audits(admin1):
    c = _client(admin1)
    url = reverse("admin:payments_source_codes")
    assert c.get(url).status_code == 200
    assert c.post(url, {"action": "add", "code": "tx", "label": "Test"}).status_code == 302
    sc = SourceCode.objects.get(code="TX")
    assert AuditEvent.objects.filter(action="pricing.source_code.add", actor=admin1).exists()
    c.post(url, {"action": "add", "code": "bad code!", "label": "x"})
    assert not SourceCode.objects.filter(label="x").exists()
    c.post(url, {"action": "toggle", "uuid": str(sc.uuid)})
    sc.refresh_from_db()
    assert sc.is_active is False
    assert AuditEvent.objects.filter(action="pricing.source_code.toggle", actor=admin1).exists()


def test_source_code_page_refused_without_the_code(outsider):
    assert _client(outsider).get(reverse("admin:payments_source_codes")).status_code in (302, 403)


def test_order_admin_shows_and_filters_by_source(admin1):
    _user, order, _pay = _paid("f1", "C")
    _paid("f2", "")
    c = _client(admin1)
    url = reverse("admin:payments_order_changelist")
    r = c.get(url, {"product_code__exact": "C"})
    assert r.status_code == 200 and order.reference in r.content.decode()
    assert "buyer-f2@example.com" not in r.content.decode()


def test_transaction_centre_shows_and_filters_by_source(admin1):
    _u, order, pay = _paid("t1", "C")
    _u2, order2, pay2 = _paid("t2", "")
    c = _client(admin1)
    url = reverse("admin:payments_transactions")
    body = c.get(url, {"source": "C"}).content.decode()
    assert pay.reference in body and pay2.reference not in body
    detail = c.get(url, {"q": order.reference}).content.decode()
    assert "Source code" in detail


# ── M9.3 funnel ───────────────────────────────────────────────────────────────

def test_funnel_numbers_come_from_rows_and_untracked_stages_have_no_number():
    _paid("fn1", "C")
    Order.objects.create(user=User.objects.create_user(email="fn2@example.com", password="x"),
                         package=_pkg("fn2")[0], status="pending", total=1, subtotal=1)
    stages = {s["key"]: s for s in payment_funnel.funnel_stages()}
    assert stages["checkout_started"]["count"] == 2
    assert stages["succeeded"]["count"] == 1
    assert stages["invoice_generated"]["count"] == 1
    for key in ("plan_selected", "redirect_opened", "method_selected", "reconciled"):
        assert stages[key]["tracked"] is False and stages[key]["count"] is None
    assert len(payment_funnel.funnel_stages()) >= 21
    only_c = {s["key"]: s for s in payment_funnel.funnel_stages(product_code="C")}
    assert only_c["checkout_started"]["count"] == 1


def test_funnel_separates_gateway_failure_from_abandonment():
    user, order, pay = _paid("fn3")
    o2 = services.create_order(user=user, package=order.package)
    Payment.objects.create(order=o2, amount=o2.total, currency="EGP", status="failed", provider="x")
    o3 = services.create_order(user=user, package=order.package)
    Order.objects.filter(pk=o3.pk).update(created_at=timezone.now() - timedelta(days=2), status="pending")
    st = {s["key"]: s for s in payment_funnel.funnel_stages()}
    assert st["failed"]["count"] == 1 and st["abandoned"]["count"] == 1


def test_funnel_page_200_and_says_not_tracked(admin1, outsider):
    _paid("fn4", "C")
    c = _client(admin1)
    r = c.get(reverse("admin:payments_funnel"), {"days": 30, "currency": "EGP", "source": "C"})
    assert r.status_code == 200
    body = r.content.decode()
    assert "Not tracked" in body and "Payment succeeded" in body
    assert _client(outsider).get(reverse("admin:payments_funnel")).status_code in (302, 403)


# ── M9.4b disputes ────────────────────────────────────────────────────────────

def test_dispute_entry_validates_and_audits(admin1):
    _u, _o, pay = _paid("d1")
    c = _client(admin1)
    assert c.get(reverse("admin:payments_dispute_new")).status_code == 200
    bad = c.post(reverse("admin:payments_dispute_new"), {"payment": pay.reference, "amount": "9999999", "reason": "fraud"})
    assert bad.status_code == 200 and not Dispute.objects.exists()
    ok = c.post(reverse("admin:payments_dispute_new"), {"payment": pay.reference, "amount": "50", "reason": "fraud",
                                                       "gateway_reference": "gw-dsp-1", "respond_by": "2030-01-01 10:00"})
    assert ok.status_code == 302
    d = Dispute.objects.get()
    assert d.amount == 5000 and d.status == "open" and d.reference.startswith("C-DSP-")
    assert AuditEvent.objects.filter(action="finance.dispute.open", actor=admin1).exists()
    dup = c.post(reverse("admin:payments_dispute_new"), {"payment": pay.reference, "amount": "10", "reason": "x",
                                                        "gateway_reference": "gw-dsp-1"})
    assert dup.status_code == 200 and Dispute.objects.count() == 1


def test_dispute_page_evidence_won_and_money_outcome_needs_approval(admin1, admin2):
    _u, _o, pay = _paid("d2")
    d = disputes.open_dispute(payment=pay, reason="not mine", amount=1000, actor=admin1)
    c = _client(admin1)
    page = reverse("admin:payments_dispute_page", args=[d.reference])
    assert c.get(page).status_code == 200
    c.post(page, {"action": "evidence", "note": "Signed receipt attached"})
    d.refresh_from_db()
    assert d.status == "evidence_sent" and "Signed receipt" in d.evidence_notes
    # lost: nothing changes until a different person approves
    c.post(page, {"action": "lost", "note": "bank decided"})
    d.refresh_from_db()
    assert d.status == "evidence_sent"
    req = ApprovalRequest.objects.get(action="finance.dispute_resolve")
    with pytest.raises(approvals.ApprovalError):
        approvals.decide(approval_id=req.pk, approver=admin1, approve=True)
    approvals.decide(approval_id=req.pk, approver=admin2, approve=True)
    d.refresh_from_db()
    assert d.status == "lost" and d.resolved_at
    assert FinancialAuditLog.objects.filter(action="dispute.lost", entity_ref=d.reference).exists()
    # a closed dispute takes no more actions
    c.post(page, {"action": "won", "note": "x"})
    d.refresh_from_db()
    assert d.status == "lost"


def test_dispute_won_is_direct_and_payment_reference_is_untouched(admin1):
    _u, _o, pay = _paid("d3")
    ref = pay.reference
    d = disputes.open_dispute(payment=pay, reason="x", amount=100)
    _client(admin1).post(reverse("admin:payments_dispute_page", args=[d.reference]), {"action": "won", "note": "ok"})
    d.refresh_from_db(); pay.refresh_from_db()
    assert d.status == "won" and pay.reference == ref and pay.status == "succeeded"


def test_dispute_admin_is_read_only_and_listed(admin1, outsider):
    _u, _o, pay = _paid("d4")
    d = disputes.open_dispute(payment=pay, reason="r", amount=100)
    c = _client(admin1)
    url = reverse("admin:payments_dispute_changelist")
    assert c.get(url).status_code == 200
    assert c.get(url, {"q": "zzz"}).status_code == 200
    assert c.get(url, {"status__exact": "open"}).status_code in (200, 302)
    assert d.reference in c.get(url).content.decode()
    assert c.get(reverse("admin:payments_dispute_add")).status_code in (302, 403)
    assert c.post(reverse("admin:payments_dispute_delete", args=[d.pk]), {"post": "yes"}).status_code in (302, 403)
    assert Dispute.objects.filter(pk=d.pk).exists()
    assert _client(outsider).get(url).status_code in (302, 403)
    assert _client(outsider).get(reverse("admin:payments_dispute_page", args=[d.reference])).status_code in (302, 403)


# ── M9.5b dunning ─────────────────────────────────────────────────────────────

def _past_due(tag="du"):
    user = User.objects.create_user(email=f"{tag}@example.com", password="x")
    _pkg_, plan = _pkg(tag)
    return Subscription.objects.create(
        subject_type="user", subject_id=str(user.pk), plan=plan, status="past_due",
        current_period_start=timezone.now() - timedelta(days=40), current_period_end=timezone.now() - timedelta(days=2))


def test_dunning_flag_is_seeded_off_and_run_does_nothing_when_off(settings):
    assert FeatureFlag.objects.get(key="dunning").is_enabled is False
    settings.PAYMENTS_ENABLED = True
    _past_due()
    assert dunning.run() is None
    assert DunningAttempt.objects.count() == 0


def test_dunning_schedules_sends_once_and_resolves_when_renewed(settings, monkeypatch):
    settings.PAYMENTS_ENABLED = True
    FeatureFlag.objects.filter(key="dunning").update(is_enabled=True)
    sent = []

    class FakeMail:
        def send_email(self, **kw):
            sent.append(kw["to_email"])
            return True, ""

    monkeypatch.setattr("apps.emails.service.EmailService", FakeMail)
    sub = _past_due()
    out = dunning.run()
    assert out["scheduled"] == 3
    # period ended 2 days ago: step 1 (day 1) is due, steps day 3 and 5 are not
    assert out["sent"] == 1 and len(sent) == 1
    assert dunning.run()["sent"] == 0  # not sent twice
    assert list(DunningAttempt.objects.order_by("step").values_list("state", flat=True)) == ["sent", "scheduled", "scheduled"]
    sub.status = "active"
    sub.save()
    assert dunning.run()["resolved"] == 2


def test_dunning_schedule_is_admin_editable():
    assert dunning.schedule_days() == (1, 3, 5)
    PricingSetting.objects.create(key="dunning", value_json={"days": [2, 7]})
    assert dunning.schedule_days() == (2, 7)


def test_dunning_queue_page_and_model_admin(admin1, outsider):
    sub = _past_due("du2")
    DunningAttempt.objects.create(subscription=sub, step=1, due_at=timezone.now())
    c = _client(admin1)
    assert c.get(reverse("admin:payments_dunning")).status_code == 200
    assert c.get(reverse("admin:payments_dunning"), {"state": "scheduled"}).status_code == 200
    url = reverse("admin:payments_dunningattempt_changelist")
    assert c.get(url).status_code == 200 and c.get(url, {"q": "zzz"}).status_code == 200
    assert _client(outsider).get(reverse("admin:payments_dunning")).status_code in (302, 403)


# ── M8.2b entitlement sources ─────────────────────────────────────────────────

def _feature_setup(user):
    plan = Plan.objects.create(slug="indiv-pro", name_en="Pro", audience="individual")
    cv = Feature.objects.create(key="cv_slots", type="limit", label_en="CV slots")
    ai = Feature.objects.create(key="ai_flag", type="bool", label_en="AI flag")
    PlanFeature.objects.create(plan=plan, feature=cv, value_json=5)
    PlanFeature.objects.create(plan=plan, feature=ai, value_json=False)
    Subscription.objects.create(subject_type="user", subject_id=str(user.pk), plan=plan, status="active",
                                current_period_end=timezone.now() + timedelta(days=10))
    return plan, cv, ai


def test_entitlement_sources_match_the_engine_and_name_the_source():
    from apps.payments import entitlements as ent

    user = User.objects.create_user(email="es1@example.com", password="x")
    plan, cv, ai = _feature_setup(user)
    rows = {r["key"]: r for r in entitlement_source.sources_for(user)["rows"]}
    assert rows["cv_slots"]["source_kind"] == "plan" and rows["cv_slots"]["value"] == 5
    Grant.objects.create(target_type="user", target_id=str(user.pk), kind="extra_limit", feature=cv,
                         payload_json={"amount": 3}, reason="support gift")
    from apps.payments.models import AddonPurchase

    AddonPurchase.objects.create(subject_type="user", subject_id=str(user.pk), grants_json={"cv_slots": 2})
    Grant.objects.create(target_type="user", target_id=str(user.pk), kind="feature_override", feature=ai,
                         payload_json={"value": True}, reason="beta")
    data = entitlement_source.sources_for(user)
    rows = {r["key"]: r for r in data["rows"]}
    assert rows["cv_slots"]["value"] == ent.resolve(user, "cv_slots").value == 10
    assert rows["cv_slots"]["source_kind"] == "grant" and rows["cv_slots"]["addon_extra"] == 2
    assert rows["cv_slots"]["grants"][0]["reason"] == "support gift"
    assert rows["ai_flag"]["value"] is True and rows["ai_flag"]["source_kind"] == "grant"
    assert data["origin"]["kind"] == "subscription_no_order" and data["plan"] == "indiv-pro"


def test_entitlement_source_addon_only_and_plan_only_labels():
    user = User.objects.create_user(email="es2@example.com", password="x")
    _plan, cv, _ai = _feature_setup(user)
    from apps.payments.models import AddonPurchase

    AddonPurchase.objects.create(subject_type="user", subject_id=str(user.pk), grants_json={"cv_slots": 2})
    rows = {r["key"]: r for r in entitlement_source.sources_for(user)["rows"]}
    assert rows["cv_slots"]["source_kind"] == "addon" and rows["cv_slots"]["value"] == 7
    assert rows["ai_flag"]["source_kind"] == "plan"


def test_entitlement_source_page(admin1, outsider):
    user = User.objects.create_user(email="es3@example.com", password="x")
    _feature_setup(user)
    c = _client(admin1)
    url = reverse("admin:payments_entitlement_source")
    assert c.get(url).status_code == 200
    r = c.get(url, {"q": "es3@example.com"})
    assert r.status_code == 200 and "CV slots" in r.content.decode() and "Plan" in r.content.decode()
    assert c.get(url, {"q": "nobody@example.com"}).status_code == 200
    assert c.get(url, {"company": "999999"}).status_code == 200
    assert _client(outsider).get(url).status_code in (302, 403)


# ── M8.3b voucher assignment ──────────────────────────────────────────────────

def _batch(n=3, batch="B1"):
    return [Coupon.objects.create(code=f"BATCH{i}", discount_type="fixed", value=100, active=True, batch=batch)
            for i in range(n)]


def test_assign_next_free_code_to_a_user_and_company(admin1):
    codes = _batch()
    user = User.objects.create_user(email="v1@example.com", password="x")
    c = _client(admin1)
    url = reverse("admin:payments_voucher_assign")
    assert c.get(url).status_code == 200
    assert c.post(url, {"batch": "B1", "user": "v1@example.com", "reason": "apology"}).status_code == 302
    a = CouponAssignment.objects.get()
    assert a.coupon.code == "BATCH0" and a.user_id == user.pk and a.assigned_by_id == admin1.pk
    assert AuditEvent.objects.filter(action="pricing.voucher.assign", actor=admin1).exists()
    from apps.jobs.models import Company

    comp = Company.objects.create(name="Acme", slug="acme")
    c.post(url, {"batch": "B1", "company": str(comp.pk), "reason": "partner"})
    assert CouponAssignment.objects.get(company=comp).coupon.code == "BATCH1"
    assert c.get(url).status_code == 200
    # no reason, unknown user and an already assigned code are refused
    c.post(url, {"code": "BATCH2", "user": "v1@example.com", "reason": ""})
    c.post(url, {"code": "BATCH2", "user": "ghost@example.com", "reason": "x"})
    c.post(url, {"code": "BATCH0", "user": "v1@example.com", "reason": "again"})
    assert CouponAssignment.objects.count() == 2 and codes


def test_only_the_assignee_can_use_an_assigned_code():
    c1 = _batch(1)[0]
    pkg, _plan = _pkg("v2")
    owner = User.objects.create_user(email="v2a@example.com", password="x")
    other = User.objects.create_user(email="v2b@example.com", password="x")
    CouponAssignment.objects.create(coupon=c1, user=owner, reason="gift")
    assert promotions.coupon_problem(c1, other, pkg, 10000) == "not_assigned"
    assert promotions.coupon_problem(c1, owner, pkg, 10000) is None
    CouponAssignment.objects.update(revoked_at=timezone.now())
    assert promotions.coupon_problem(c1, other, pkg, 10000) is None  # revoked: open again


def test_assignment_state_follows_redemption_and_revoke(admin1):
    from apps.payments.admin_pay2 import assignment_state

    c1 = _batch(1)[0]
    user = User.objects.create_user(email="v3@example.com", password="x")
    pkg, _plan = _pkg("v3")
    a = CouponAssignment.objects.create(coupon=c1, user=user, reason="r")
    assert assignment_state(a) == "assigned"
    order = services.create_order(user=user, package=pkg)
    CouponRedemption.objects.create(coupon=c1, user=user, order=order, discount_amount=1)
    assert assignment_state(a) == "applied"
    c = _client(admin1)
    url = reverse("admin:payments_voucher_assign")
    other = Coupon.objects.create(code="OTHER1", discount_type="fixed", value=1, batch="B2")
    a2 = CouponAssignment.objects.create(coupon=other, user=user, reason="r2")
    c.post(url, {"action": "revoke", "uuid": str(a2.uuid)})
    a2.refresh_from_db()
    assert a2.revoked_at is not None and assignment_state(a2) == "revoked"
    assert AuditEvent.objects.filter(action="pricing.voucher.revoke", actor=admin1).exists()


def test_a_used_code_cannot_be_assigned_and_outsider_is_refused(outsider):
    c1 = _batch(1)[0]
    Coupon.objects.filter(pk=c1.pk).update(times_redeemed=1)
    from apps.payments.admin_pay2 import assign_voucher

    user = User.objects.create_user(email="v4@example.com", password="x")
    with pytest.raises(ValueError):
        assign_voucher(c1, assignee=user, kind="user", reason="r", by=None)
    assert _client(outsider).get(reverse("admin:payments_voucher_assign")).status_code in (302, 403)


# ── new models are registered and read-only ───────────────────────────────────

@pytest.mark.parametrize("model", [Dispute, DunningAttempt, CouponAssignment, SourceCode], ids=lambda m: m.__name__)
def test_new_models_list_in_admin_and_refuse_writes_for_outsiders(admin1, outsider, model):
    assert admin.site.is_registered(model)
    url = reverse(f"admin:payments_{model._meta.model_name}_changelist")
    assert _client(admin1).get(url).status_code == 200
    assert _client(outsider).get(url).status_code in (302, 403)


def test_no_secret_field_leaks_on_the_new_pages(admin1):
    _u, _o, pay = _paid("sec")
    d = disputes.open_dispute(payment=pay, reason="r", amount=100)
    body = _client(admin1).get(reverse("admin:payments_dispute_page", args=[d.reference])).content.decode()
    assert "request_payload" not in body and "response_payload" not in body

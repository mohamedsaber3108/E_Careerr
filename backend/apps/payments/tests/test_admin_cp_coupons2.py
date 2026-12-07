"""Admin gaps: batch-generated coupon codes (master spec 8.3) and the manual referral reward [admin-cp coupons2]."""
import time
from datetime import timedelta
from unittest import mock

import pytest
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.core import admin_stepup, approvals
from apps.core.models import AdminRoleAssignment, ApprovalRequest, AuditEvent
from apps.payments import admin_coupons, promotions
from apps.payments.models import (
    Coupon, Grant, Order, Package, Plan, PricingSetting, Referral,
)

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
    return _staff("cp2-admin1@example.com")


@pytest.fixture
def admin2():
    return _staff("cp2-admin2@example.com")


@pytest.fixture
def outsider():
    return _staff("cp2-outsider@example.com", role="user", extra_roles=("tech_operator",))


@pytest.fixture
def template():
    pkg = Package.objects.create(name="Pro", slug="pro-cp2", price_amount=10000, is_active=True)
    c = Coupon.objects.create(code="TPL", discount_type="percent", value=15, max_redemptions=1, per_user_limit=1,
                              min_amount=500, first_purchase_only=True, audience="individual",
                              expires_at=timezone.now() + timedelta(days=30))
    c.packages.add(pkg)
    return c


def _generate(client, tpl, **over):
    data = {"template": str(tpl.uuid), "count": 20, "prefix": "sum", "length": 8, "reason": "summer campaign"}
    data.update(over)
    return client.post(reverse("admin:payments_coupon_generate"), data)


# ── generation ────────────────────────────────────────────────────────────────

def test_generate_page_200_and_refused_without_role(admin1, outsider, template):
    assert _client(admin1).get(reverse("admin:payments_coupon_generate")).status_code == 200
    r = _client(outsider).get(reverse("admin:payments_coupon_generate"))
    assert r.status_code in (302, 403)
    assert _generate(_client(outsider), template).status_code in (302, 403)
    assert Coupon.objects.filter(batch__gt="").count() == 0


def test_generate_creates_unique_inactive_copies_of_the_template_rules(admin1, template):
    r = _generate(_client(admin1), template)
    assert r.status_code == 302
    rows = Coupon.objects.exclude(code="TPL")
    assert rows.count() == 20
    assert len({c.code for c in rows}) == 20
    assert len({c.batch for c in rows}) == 1 and rows[0].batch
    for c in rows:
        assert c.code.startswith("SUM-") and len(c.code) == 4 + 8
        assert c.active is False and c.times_redeemed == 0
        assert (c.discount_type, c.value, c.max_redemptions, c.per_user_limit, c.min_amount, c.first_purchase_only,
                c.audience, c.expires_at) == ("percent", 15, 1, 1, 500, True, "individual", template.expires_at)
        assert list(c.packages.values_list("slug", flat=True)) == ["pro-cp2"]
    ev = AuditEvent.objects.get(action="pricing.coupon.batch_generate")
    assert ev.reason == "summer campaign"
    assert r["Location"].endswith(f"/payments/coupon-batch/{rows[0].batch}/")


def test_generate_validation_limits(admin1, template):
    c = _client(admin1)
    for over in ({"count": 5001}, {"count": 0}, {"count": "x"}, {"prefix": "bad prefix!"}, {"prefix": "A" * 13},
                 {"length": 5}, {"length": 25}, {"reason": " "}, {"template": ""}):
        assert _generate(c, template, **over).status_code == 200, over
    assert Coupon.objects.count() == 1
    ok = _generate(c, template, count=5000, length=12, prefix="")
    assert ok.status_code == 302 and Coupon.objects.filter(batch__gt="").count() == 5000


def test_generate_retries_on_a_code_clash_and_stays_unique(admin1, template):
    real = admin_coupons._candidates
    calls = []

    def clashing(n, prefix, length):
        calls.append(1)
        if len(calls) == 1:
            Coupon.objects.create(code="SUM-AAAAAAAA", discount_type="fixed", value=1)
            return {"SUM-AAAAAAAA"} | {f"SUM-CLASH{i:03d}" for i in range(n - 1)}
        return real(n, prefix, length)

    with mock.patch.object(admin_coupons, "_candidates", clashing):
        assert _generate(_client(admin1), template, count=10).status_code == 302
    assert len(calls) == 2  # the taken code leaves a shortfall, so the batch is retried once
    batch = Coupon.objects.exclude(batch="")
    assert batch.count() == 10 and len({c.code for c in batch}) == 10


def test_generate_is_all_or_nothing_when_the_db_unique_index_trips(admin1, template):
    with mock.patch("apps.payments.admin_coupons.Coupon.objects.bulk_create", side_effect=IntegrityError("dup")):
        r = _generate(_client(admin1), template)
    assert r.status_code == 200
    assert Coupon.objects.exclude(code="TPL").count() == 0


def test_generate_refuses_a_template_whose_percent_is_over_the_margin_cap(admin1):
    PricingSetting.objects.create(key="max_discount_percent", value_json={"percent": 30})
    big = Coupon.objects.create(code="BIGTPL", discount_type="percent", value=60)
    assert _generate(_client(admin1), big).status_code == 200
    assert Coupon.objects.filter(batch__gt="").count() == 0


def test_changelist_action_sends_one_template_to_the_generate_page(admin1, template):
    r = _client(admin1).post(reverse("admin:payments_coupon_changelist"),
                             {"action": "generate_codes_from", ACTION_CHECKBOX_NAME: [template.pk]})
    assert r.status_code == 302 and str(template.uuid) in r["Location"]
    page = _client(admin1).get(r["Location"])
    assert page.status_code == 200 and str(template.uuid) in page.content.decode()


# ── switching on = two-person approval ────────────────────────────────────────

def test_batch_page_and_activation_needs_a_second_approver(admin1, admin2, template):
    c = _client(admin1)
    batch = Coupon.objects.none()
    _generate(c, template, count=5)
    batch_id = Coupon.objects.exclude(batch="").first().batch
    page = c.get(reverse("admin:payments_coupon_batch", args=[batch_id]))
    assert page.status_code == 200 and batch_id in page.content.decode()
    assert c.get(reverse("admin:payments_coupon_batch", args=["nope"])).status_code == 404
    r = c.post(reverse("admin:payments_coupon_batch", args=[batch_id]), {"action": "request_activation"})
    assert r.status_code == 302
    assert Coupon.objects.filter(batch=batch_id, active=True).count() == 0
    req = ApprovalRequest.objects.get(action="pricing.promotion_activate", payload__batch=batch_id)
    with pytest.raises(approvals.ApprovalError):
        approvals.decide(approval_id=req.pk, approver=admin1, approve=True)  # not the requester
    approvals.decide(approval_id=req.pk, approver=admin2, approve=True)
    assert Coupon.objects.filter(batch=batch_id, active=True).count() == 5


# ── CSV: exports.run + step-up + audit ────────────────────────────────────────

def test_csv_needs_exports_run_and_is_audited(admin1, template):
    c = _client(admin1)
    _generate(c, template, count=7)
    batch_id = Coupon.objects.exclude(batch="").first().batch
    r = c.get(reverse("admin:payments_coupon_batch_csv", args=[batch_id]))
    assert r.status_code == 200 and r["Content-Type"].startswith("text/csv")
    lines = r.content.decode().strip().splitlines()
    assert lines[0].startswith("code,state") and len(lines) == 8
    assert AuditEvent.objects.filter(action="admin.export", target=f"coupon_batch:{batch_id}").exists()


def test_csv_refused_to_a_role_without_exports_run(template, outsider):
    Coupon.objects.create(code="X-1", discount_type="fixed", value=1, batch="B1")
    r = _client(outsider).get(reverse("admin:payments_coupon_batch_csv", args=["B1"]))
    assert r.status_code in (302, 403) and b"X-1" not in r.content
    pricing_only = _staff("cp2-price@example.com", role="user", extra_roles=("tech_operator", "pricing_operator"))
    from apps.core import rbac
    if rbac.has_admin_permission(pricing_only, "pricing.manage") and not rbac.has_admin_permission(pricing_only, "exports.run"):
        assert _client(pricing_only).get(reverse("admin:payments_coupon_batch_csv", args=["B1"])).status_code in (302, 403)


def test_csv_asks_for_step_up_first(admin1, template, monkeypatch):
    c = _client(admin1)
    _generate(c, template, count=3)
    batch_id = Coupon.objects.exclude(batch="").first().batch
    monkeypatch.setattr(admin_stepup, "_mfa_on", lambda: True)
    url = reverse("admin:payments_coupon_batch_csv", args=[batch_id])
    r = c.get(url)
    assert r.status_code == 200 and not r["Content-Type"].startswith("text/csv")
    assert AuditEvent.objects.filter(action="admin.stepup_required", target="bulk_export").exists()
    assert not AuditEvent.objects.filter(action="admin.export", target=f"coupon_batch:{batch_id}").exists()
    s = c.session
    s[admin_stepup.SESSION_KEY] = {"uid": admin1.pk, "at": time.time()}
    s.save()
    assert c.get(url)["Content-Type"].startswith("text/csv")
    assert AuditEvent.objects.filter(action="admin.export", target=f"coupon_batch:{batch_id}").exists()


# ── redemption stays on the existing service ──────────────────────────────────

def test_batch_code_redeems_once_through_the_existing_service(admin1, admin2, template):
    c = _client(admin1)
    _generate(c, template, count=2, prefix="")
    first = Coupon.objects.exclude(batch="").first()
    Coupon.objects.filter(batch=first.batch).update(active=True, audience="", first_purchase_only=False,
                                                    expires_at=None)
    pkg = Package.objects.get(slug="pro-cp2")
    u1 = User.objects.create_user(email="r1@example.com", password="x")
    u2 = User.objects.create_user(email="r2@example.com", password="x")
    o1 = promotions.create_order(user=u1, package=pkg, coupon_code=first.code)
    assert o1.discount > 0
    with pytest.raises(promotions.PromotionError):
        promotions.create_order(user=u2, package=pkg, coupon_code=first.code)  # max_redemptions=1 copied


# ── manual referral reward ────────────────────────────────────────────────────

@pytest.fixture
def program():
    Plan.objects.create(slug="individual-pro", name_en="Pro", audience="individual", is_active=True)
    PricingSetting.objects.create(key="referral_program", value_json={
        "enabled": True, "reward_plan": "individual-pro", "reward_months": 1, "both_sides": True,
        "yearly_cap_months": 2})


def _ref(tag="a"):
    a = User.objects.create_user(email=f"referrer-{tag}@example.com", password="x")
    b = User.objects.create_user(email=f"referee-{tag}@example.com", password="x")
    return Referral.objects.create(referrer=a, referee=b)


def _reward_url(ref):
    return reverse("admin:payments_referral_reward", args=[ref.pk])


def test_reward_page_200_and_refused_without_role(admin1, outsider, program):
    ref = _ref()
    assert _client(admin1).get(_reward_url(ref)).status_code == 200
    assert _client(outsider).get(_reward_url(ref)).status_code in (302, 403)
    assert _client(outsider).post(_reward_url(ref), {"reason": "x"}).status_code in (302, 403)
    ref.refresh_from_db()
    assert ref.status == "pending"


def test_reward_needs_a_reason_then_grants_once_and_audits(admin1, program):
    ref = _ref()
    c = _client(admin1)
    assert c.post(_reward_url(ref), {"reason": " "}).status_code == 200
    assert Grant.objects.count() == 0
    assert c.post(_reward_url(ref), {"reason": "payment webhook was down"}).status_code == 302
    ref.refresh_from_db()
    assert ref.status == "rewarded" and ref.rewarded_at
    assert Grant.objects.count() == 2  # referrer and referee, as the automatic path
    assert AuditEvent.objects.filter(action="pricing.referral.manual_reward", reason="payment webhook was down").exists()
    again = c.post(_reward_url(ref), {"reason": "again"})
    assert again.status_code == 200 and Grant.objects.count() == 2  # never twice


def test_automatic_path_does_not_double_a_manually_rewarded_referral(admin1, program):
    ref = _ref()
    _client(admin1).post(_reward_url(ref), {"reason": "missed"})
    pkg = Package.objects.create(name="P", slug="p-ref", price_amount=1000)
    order = Order.objects.create(user=ref.referee, package=pkg, status="paid", subtotal=1000, total=1000)
    assert promotions.qualify_referral(order) is None
    assert Grant.objects.count() == 2


def test_reward_over_the_yearly_cap_creates_a_two_person_approval(admin1, admin2, program):
    referrer = User.objects.create_user(email="cap-referrer@example.com", password="x")
    for i in range(2):  # the cap is 2 months a year and 2 are already used
        Referral.objects.create(referrer=referrer, referee=User.objects.create_user(email=f"old{i}@example.com", password="x"),
                                status="rewarded", rewarded_at=timezone.now())
    ref = Referral.objects.create(referrer=referrer, referee=User.objects.create_user(email="new@example.com", password="x"))
    c = _client(admin1)
    assert c.post(_reward_url(ref), {"reason": "owner promised it"}).status_code == 302
    ref.refresh_from_db()
    assert ref.status == "pending" and Grant.objects.count() == 0
    req = ApprovalRequest.objects.get(action="pricing.referral_reward")
    approvals.decide(approval_id=req.pk, approver=admin2, approve=True)
    ref.refresh_from_db()
    assert ref.status == "rewarded" and Grant.objects.count() == 2
    # approving a second request for the same referral gives nothing more
    req2 = approvals.create_request(user=admin1, action="pricing.referral_reward",
                                    payload={"referral": str(ref.pk), "reason": "x"}, summary="dup")
    approvals.decide(approval_id=req2.pk, approver=admin2, approve=True)
    assert Grant.objects.count() == 2


def test_rejected_for_abuse_cannot_be_rewarded_but_cap_rejection_can(admin1, program):
    abuse = _ref("abuse")
    abuse.status, abuse.note = "rejected", "abuse"
    abuse.save()
    c = _client(admin1)
    assert c.post(_reward_url(abuse), {"reason": "try"}).status_code == 200
    assert Grant.objects.count() == 0
    capped = _ref("cap")
    capped.status, capped.note = "rejected", "referrer yearly cap reached"
    capped.save()
    assert c.post(_reward_url(capped), {"reason": "cap lifted"}).status_code == 302
    capped.refresh_from_db()
    assert capped.status == "rewarded"


def test_reward_action_on_the_referral_changelist(admin1, program):
    ref = _ref()
    c = _client(admin1)
    url = reverse("admin:payments_referral_changelist")
    assert c.get(url).status_code == 200
    r = c.post(url, {"action": "reward_referral", ACTION_CHECKBOX_NAME: [ref.pk]})
    assert r.status_code == 302 and r["Location"].endswith(_reward_url(ref))
    two = _ref("two")
    r = c.post(url, {"action": "reward_referral", ACTION_CHECKBOX_NAME: [ref.pk, two.pk]})
    assert r.status_code in (200, 302) and Grant.objects.count() == 0

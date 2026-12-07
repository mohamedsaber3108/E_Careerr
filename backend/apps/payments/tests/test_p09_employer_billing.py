"""P09 employer billing: the company owns its plan, add-ons and invoices; only billing roles see them; seat and
job-post add-ons count only after a verified payment and roll back on refund; company VAT override on the invoice."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag
from apps.employers.models import EmployerProfile, EmployerTeamMember
from apps.jobs.models import Company
from apps.payments import addons, entitlements as ent, invoices, services
from apps.payments.models import (AddonPurchase, Invoice, Order, Package, Payment, Plan, PlanPrice, PricingSetting,
                                  Subscription)
from apps.payments.tests.gating_support import switch

pytestmark = pytest.mark.django_db
User = get_user_model()


@pytest.fixture
def team():
    company = Company.objects.create(name="Acme Hiring", slug="acme-hiring", industry="technology",
                                     website="https://acme.example.com", is_active=True)
    members = {}
    for role in ("owner", "admin", "recruiter", "viewer"):
        u = User.objects.create_user(email=f"{role}@acme.example.com", password="x", role="employer")
        if role == "owner":
            EmployerProfile.objects.create(user=u, company=company, job_title="CEO", is_verified=True)
        EmployerTeamMember.objects.create(user=u, company=company, role=role, is_active=True,
                                          accepted_at=timezone.now())
        members[role] = u
    return company, members


def _client(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


def _company_order(company, buyer, *, amount=11400, slug="emp-growth", plan=True):
    pkg = Package.objects.filter(slug=slug).first() or Package.objects.create(
        name="Growth", slug=slug, price_amount=amount, audience="employer", interval="month")
    if plan and not PlanPrice.objects.filter(package=pkg).exists():
        p = Plan.objects.create(slug=f"plan-{slug}", name_en="Growth", name_ar="جروث", audience="employer")
        PlanPrice.objects.create(plan=p, package=pkg, interval="month", amount=amount, version=1, is_active=True)
    order = services.create_order(user=buyer, package=pkg, company=company)
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP", provider="", status="pending")
    services.mark_order_paid(order=order, payment=pay)
    order.refresh_from_db(); pay.refresh_from_db()
    return order, pay


# ── (1) the company owns it; billing roles only ─────────────────────────────

def test_company_plan_belongs_to_the_company_not_the_buyer(team):
    company, m = team
    order, _pay = _company_order(company, m["admin"])
    sub = Subscription.objects.get(order=order)
    assert (sub.subject_type, sub.subject_id) == ("company", str(company.pk))
    assert not Subscription.objects.filter(subject_type="user", subject_id=str(m["admin"].pk)).exists()


@pytest.mark.parametrize("role,ok", [("owner", True), ("admin", True), ("recruiter", False), ("viewer", False)])
def test_billing_roles_see_company_invoices_and_usage(team, role, ok):
    company, m = team
    order, _pay = _company_order(company, m["owner"])
    inv = Invoice.objects.get(order=order)
    c = _client(m[role])
    lst = c.get("/api/v1/payments/invoices/?scope=company")
    one = c.get(f"/api/v1/payments/invoices/{inv.reference}/")
    usage = c.get("/api/v1/employer/profile/billing/")
    if ok:
        assert lst.status_code == 200 and [i["reference"] for i in lst.json()["data"]["invoices"]] == [inv.reference]
        assert one.status_code == 200 and usage.status_code == 200
    else:
        assert lst.status_code == 403 and usage.status_code == 403
        assert one.status_code == 404  # an invoice they may not see looks like an unknown one


def test_a_removed_member_loses_billing_access(team):
    company, m = team
    order, _pay = _company_order(company, m["admin"])  # the admin bought it
    inv = Invoice.objects.get(order=order)
    EmployerTeamMember.objects.filter(user=m["admin"]).update(is_active=False)
    c = _client(m["admin"])
    assert c.get("/api/v1/payments/invoices/?scope=company").status_code == 403
    assert c.get(f"/api/v1/payments/invoices/{inv.reference}/").status_code == 404
    assert c.get(f"/api/v1/payments/orders/{order.reference}/").status_code == 404
    assert c.get("/api/v1/payments/invoices/").json()["data"] == []  # not in a personal list either


def test_a_removed_owner_with_a_leftover_profile_loses_billing_access(team):
    company, m = team
    order, _pay = _company_order(company, m["owner"])
    EmployerTeamMember.objects.filter(user=m["owner"]).update(is_active=False)  # profile stays
    c = _client(m["owner"])
    assert c.get("/api/v1/payments/invoices/?scope=company").status_code == 403
    assert c.get("/api/v1/employer/profile/billing/").status_code in (403, 404)  # no company resolved


def test_a_profile_owner_with_no_team_row_is_still_the_owner(team):
    company, m = team
    EmployerTeamMember.objects.filter(user=m["owner"]).delete()
    _company_order(company, m["admin"])
    assert _client(m["owner"]).get("/api/v1/payments/invoices/?scope=company").status_code == 200


def test_only_billing_roles_can_buy_for_the_company(team, settings):
    company, m = team
    settings.PAYMENTS_ENABLED = True
    FeatureFlag.objects.update_or_create(key="checkout", defaults={"label": "x", "is_enabled": True})
    cache.clear()
    Package.objects.create(name="Starter", slug="emp-starter", price_amount=0, audience="employer")
    r = _client(m["recruiter"]).post("/api/v1/payments/checkout/", {"package": "emp-starter"}, format="json")
    assert r.status_code == 403 and Order.objects.count() == 0
    r = _client(m["admin"]).post("/api/v1/payments/checkout/", {"package": "emp-starter"}, format="json")
    assert r.status_code == 200 and Order.objects.get().company == company


# ── (2) seat and job-post add-ons ───────────────────────────────────────────

@pytest.fixture
def catalogue():
    call_command("seed_pricing_catalog", verbosity=0)  # employer-free: 1 seat, 1 job post
    cache.clear()
    PricingSetting.objects.update_or_create(key="addons", defaults={"value_json": {
        "addon-seats-2": {"grants": {"seats": 2}},
        "addon-single-job-post": {"grants": {"job_posts_active": 1}, "duration_days": 30}}})
    for slug, amount in (("addon-seats-2", 19900), ("addon-single-job-post", 24900)):
        Package.objects.update_or_create(slug=slug, defaults={"name": slug, "price_amount": amount,
                                                              "audience": "employer", "is_active": True})


@pytest.mark.parametrize("slug,key,extra", [("addon-seats-2", "seats", 2), ("addon-single-job-post",
                                                                           "job_posts_active", 1)])
def test_addon_raises_company_limit_only_after_payment_and_rolls_back_on_refund(team, catalogue, slug, key, extra):
    company, m = team
    switch(True)
    base = ent.resolve(company, key).value
    order = addons.create_addon_order(user=m["admin"], package_slug=slug)
    assert order.company == company
    addons.fulfil(order)  # not paid: nothing
    assert ent.resolve(company, key).value == base and AddonPurchase.objects.count() == 0
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP", provider="", status="pending")
    services.mark_order_paid(order=order, payment=pay)
    purchase = addons.fulfil(order)
    assert (purchase.subject_type, purchase.subject_id) == ("company", str(company.pk))
    assert ent.resolve(company, key).value == base + extra
    assert ent.pick_subject(m["recruiter"], key).type == "company"  # every member works under the company limit
    services.refund_payment(payment=pay, reason="test")
    assert ent.resolve(company, key).value == base


def test_recruiter_cannot_buy_a_company_addon(team, catalogue):
    _company, m = team
    with pytest.raises(addons.AddonError) as e:
        addons.create_addon_order(user=m["recruiter"], package_slug="addon-seats-2")
    assert e.value.code == "company_required"


# ── (3) company VAT override on the invoice ──────────────────────────────────

def test_company_invoice_is_vat_inclusive_by_default_and_names_the_company(team):
    company, m = team
    PricingSetting.objects.update_or_create(key="vat", defaults={"value_json": {"rate_percent": 14}})
    order, _pay = _company_order(company, m["owner"], slug="emp-vat")
    doc = invoices.invoice_document(Invoice.objects.get(order=order))
    assert doc["vat_included"] and doc["vat_rate_percent"] == "14" and doc["vat_amount"] == 1400
    assert doc["buyer"]["company"] == "Acme Hiring" and doc["net"] + doc["vat_amount"] == doc["total"] == 11400
    _s, text_en, _h = invoices.render(doc, "en")
    _s, text_ar, html_ar = invoices.render(doc, "ar")
    assert "Acme Hiring" in text_en and "VAT 14% (included)" in text_en
    assert "Acme Hiring" in text_ar and 'dir="rtl"' in html_ar


def test_company_override_exclusive_shows_vat_not_included(team):
    company, m = team
    PricingSetting.objects.update_or_create(key="vat", defaults={"value_json": {
        "rate_percent": 14, "companies_price_includes_vat": False, "individuals_price_includes_vat": True}})
    order, _pay = _company_order(company, m["owner"], slug="emp-excl")
    doc = invoices.invoice_document(Invoice.objects.get(order=order))
    assert doc["vat_included"] is False and doc["vat_amount"] == 0 and doc["total"] == 11400
    _s, text_en, _h = invoices.render(doc, "en")
    assert "VAT not included" in text_en

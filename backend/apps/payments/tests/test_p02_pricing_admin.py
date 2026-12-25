"""P02: suggested plan values, VAT, add-ons, SPRINT bundle, custom company packages, grandfathering."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.core import approvals
from apps.core.models import AuditEvent
from apps.payments import catalogue_suggested as s
from apps.payments import price_schedule
from apps.payments import entitlements as ent
from apps.payments.models import (AddonSpec, Bundle, Feature, Grant, Package, Plan, PlanFeature, PlanPrice,
                                  PricingSetting, Subscription)

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/payments/admin/pricing/"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _client(email="p02-admin@example.test"):
    u = User.objects.create_user(email=email, password=None, role="admin")
    c = APIClient()
    c.force_authenticate(u)
    return c, u


def _seed():
    call_command("seed_pricing_catalog", verbosity=0)


def _cell(plan, key):
    return PlanFeature.objects.filter(plan__slug=plan, feature__key=key).first()


# ---- (1) suggested values

def test_seed_writes_the_suggested_table_and_marks_it():
    _seed()
    for key, per_plan in s.SUGGESTED.items():
        for slug in s.ALL_PLANS:
            cell = _cell(slug, key)
            if slug in per_plan:
                assert cell is not None and cell.value_json == per_plan[slug], (key, slug)
                assert cell.source == s.SUGGESTED_SOURCE
            else:
                assert cell is None, (key, slug)
    assert _cell("individual-plus", "ats_score").value_json == -1
    assert _cell("individual-pro", "career_brain").value_json == "full"
    assert not Plan.objects.filter(slug__in=("employer-free",), plan_features__feature__key="cover_letters").exists()
    for key in ("featured_jobs", "priority_support"):
        assert "Planned" in Feature.objects.get(key=key).description
    assert not ent.enforced()


def test_seed_never_overwrites_an_admin_changed_cell_and_is_idempotent():
    _seed()
    cell = _cell("individual-pro", "cover_letters")
    cell.value_json, cell.source = 99, s.ADMIN_SOURCE
    cell.save()
    _seed()
    assert _cell("individual-pro", "cover_letters").value_json == 99
    assert PlanFeature.objects.count() == PlanFeature.objects.count()
    n = PlanFeature.objects.count()
    _seed()
    assert PlanFeature.objects.count() == n


def test_old_placeholder_cells_are_replaced_only_on_an_unedited_plan():
    _seed()
    for slug in ("individual-pro", "individual-plus"):
        plan = Plan.objects.get(slug=slug)
        PlanFeature.objects.filter(plan=plan, feature__key="cover_letters").update(value_json=0, source="")
    Plan.objects.filter(slug="individual-plus").update(admin_edited=True)
    s.apply_suggested(Plan, Feature, PlanFeature)
    assert _cell("individual-pro", "cover_letters").value_json == 40
    assert _cell("individual-plus", "cover_letters").value_json == 0  # an admin edited this plan


def test_admin_matrix_edit_marks_the_cell_admin():
    _seed()
    c, _ = _client()
    plan = Plan.objects.get(slug="individual-pro")
    r = c.put(f"{BASE}plans/{plan.uuid}/matrix/", {"values": {"cover_letters": 55}, "reason": "owner"}, format="json")
    assert r.status_code == 200
    assert _cell("individual-pro", "cover_letters").source == s.ADMIN_SOURCE
    r = c.put(f"{BASE}plans/{plan.uuid}/matrix/", {"values": {"career_goals": 7, "resume_builder": True},
                                                   "reason": "owner"}, format="json")
    assert r.status_code == 200, r.content  # career_goals is a limit, resume_builder a switch


# ---- (2) VAT

def test_vat_one_setting_inclusive_for_all_and_public():
    _seed()
    vat = PricingSetting.objects.get(key="vat").value_json
    assert vat["rate_percent"] == 14 and vat["display_mode"] == "inclusive"
    assert vat["audience_override"] == {"individual": "inclusive", "employer": "inclusive"}
    pub = APIClient().get("/api/v1/payments/catalogue/").json()["data"]
    assert pub["vat"]["display_mode"] == "inclusive" and pub["vat"]["audience_override"]["employer"] == "inclusive"
    assert not PlanPrice.objects.filter(is_active=True).exists()


def test_vat_edit_validates_and_keeps_override_default():
    _seed()
    c, _ = _client()
    ok = c.put(BASE + "settings/", {"key": "vat", "reason": "accountant",
                                    "value": {"rate_percent": 14, "display_mode": "inclusive",
                                              "audience_override": {"employer": "exclusive"}}}, format="json")
    assert ok.status_code == 200, ok.content
    assert ok.json()["data"]["value"]["audience_override"] == {"individual": "inclusive", "employer": "exclusive"}
    for bad in ({"rate_percent": 14, "display_mode": "sometimes"},
                {"rate_percent": 14, "audience_override": {"company": "inclusive"}},
                {"rate_percent": 14, "audience_override": {"employer": "maybe"}}):
        assert c.put(BASE + "settings/", {"key": "vat", "value": bad, "reason": "x"}, format="json").status_code == 400


# ---- (3) add-ons

def test_addons_seeded_inactive_with_urgent_badge_and_search_pass():
    _seed()
    assert Feature.objects.get(key="urgent_badge").type == "limit"
    pkgs = Package.objects.filter(addon_spec__isnull=False)
    assert pkgs.count() == 8 and not pkgs.filter(is_active=True).exists()
    boost = Package.objects.get(slug="addon-featured-boost")
    assert boost.price_amount == 14900 and boost.addon_spec.grants_json == {"featured_jobs": 1}
    assert boost.addon_spec.duration_days == 7
    n = Package.objects.count()
    _seed()
    assert Package.objects.count() == n


def test_addon_admin_create_edit_and_activation_needs_second_approver():
    _seed()
    c, _ = _client()
    r = c.post(BASE + "addons/", {"slug": "addon-test", "name_en": "Test", "audience": "individual", "amount": 1000,
                                   "grants": {"voice_interviews": 2}, "reason": "new"}, format="json")
    assert r.status_code == 201, r.content
    uuid = r.json()["data"]["uuid"]
    assert r.json()["data"]["is_active"] is False
    assert c.post(BASE + "addons/", {"slug": "addon-bad", "name_en": "B", "audience": "individual", "amount": 1,
                                      "grants": {"job_search": 1}, "reason": "r"}, format="json").status_code == 400
    r = c.patch(f"{BASE}addons/{uuid}/", {"amount": 1500, "reason": "price"}, format="json")
    assert r.status_code == 200 and r.json()["data"]["amount"] == 1500
    r = c.patch(f"{BASE}addons/{uuid}/", {"is_active": True, "reason": "go"}, format="json")
    assert r.status_code == 202
    assert not Package.objects.get(uuid=uuid).is_active
    _, second = _client("p02-second@example.test")
    approvals.decide(approval_id=r.json()["data"]["approval_id"], approver=second, approve=True)
    assert Package.objects.get(uuid=uuid).is_active
    assert c.patch(f"{BASE}addons/{uuid}/", {"amount": 9, "reason": "x"}, format="json").status_code == 400  # locked
    assert c.patch(f"{BASE}addons/{uuid}/", {"is_active": False, "reason": "off"}, format="json").status_code == 200
    assert AuditEvent.objects.filter(action="pricing.addon.update").exists()


# ---- (4) SPRINT bundle

def test_sprint_bundle_admin_inactive_and_activation_approval():
    _seed()
    Package.objects.get_or_create(slug="employer-growth", defaults={"name": "Growth", "audience": "employer"})
    call_command("seed_pricing_catalog", verbosity=0)
    sprint = Bundle.objects.get(slug="sprint")
    assert not sprint.is_active and sprint.price_amount == 179900
    assert sorted((i.package.slug, i.quantity) for i in sprint.items.all()) == [
        ("addon-featured-boost", 3), ("employer-growth", 1)]
    c, _ = _client()
    assert c.get(BASE + "bundles/").json()["data"]["bundles"][0]["slug"] == "sprint"
    r = c.patch(f"{BASE}bundles/{sprint.uuid}/", {"amount": 170000, "reason": "p"}, format="json")
    assert r.status_code == 200 and r.json()["data"]["amount"] == 170000
    r = c.patch(f"{BASE}bundles/{sprint.uuid}/", {"is_active": True, "reason": "go"}, format="json")
    assert r.status_code == 202 and not Bundle.objects.get(slug="sprint").is_active
    r = c.post(BASE + "bundles/", {"slug": "x", "name_en": "X", "amount": 1,
                                    "items": [{"package": "nope", "quantity": 1}], "reason": "r"}, format="json")
    assert r.status_code == 400


# ---- (5) custom company package

def _company():
    from apps.jobs.models import Company
    return Company.objects.create(name="Acme", slug="acme-p02")


def test_custom_package_clone_edit_assign_and_price_needs_second_approver():
    _seed()
    co = _company()
    c, _ = _client()
    r = c.post(BASE + "custom-packages/", {"company_id": co.pk, "name_en": "Acme deal",
                                            "limits": {"seats": 7, "api_access": False}, "assign": True,
                                            "reason": "signed deal"}, format="json")
    assert r.status_code == 201, r.content
    data = r.json()["data"]
    assert data["features"]["seats"] == 7 and data["features"]["candidate_search"] == -1  # rest from the template
    plan = Plan.objects.get(slug=data["slug"])
    assert plan.company_id == co.pk and plan.is_custom and not plan.is_public
    assert ent.resolve(ent.Subject("company", str(co.pk)), "seats").value == 7
    assert AuditEvent.objects.filter(action="pricing.custom_package.create").exists()
    assert not Plan.objects.get(slug="employer-custom-template").plan_features.filter(feature__key="seats", value_json=7)
    assert c.get(f"{BASE}custom-packages/?company_id={co.pk}").json()["data"]["packages"][0]["assigned"] is True
    # unassign, then assign again
    assert c.post(f"{BASE}custom-packages/{plan.uuid}/assign/", {"assign": False, "reason": "end"},
                  format="json").status_code == 200
    assert not Grant.objects.filter(plan=plan, revoked_at__isnull=True).exists()
    assert c.post(f"{BASE}custom-packages/{plan.uuid}/assign/", {"reason": "again"}, format="json").status_code == 200
    # the price goes through the dual-approval endpoint
    r = c.post(f"{BASE}plans/{plan.uuid}/prices/", {"interval": "month", "amount": 700000, "reason": "deal"},
               format="json")
    assert r.status_code == 201 and not PlanPrice.objects.get(plan=plan).is_active
    for bad in ({"company_id": 99999999, "name_en": "x"}, {"company_id": co.pk, "name_en": ""},
                {"company_id": co.pk, "name_en": "x", "limits": {"nope": 1}},
                {"company_id": co.pk, "name_en": "x", "limits": {"seats": -3}},
                {"company_id": co.pk, "name_en": "x", "template": "employer-growth"}):
        assert c.post(BASE + "custom-packages/", dict(bad, reason="r"), format="json").status_code == 400


# ---- (6) grandfathering

def test_grandfathering_switch_on_price_versions():
    _seed()
    c, _ = _client()
    plan = Plan.objects.get(slug="employer-starter")
    old = PlanPrice.objects.get(plan=plan, interval="month")
    old.is_active = True
    old.save()
    u = User.objects.create_user(email="p02-sub@example.test", password=None, role="employer")
    sub = Subscription.objects.create(subject_type="user", subject_id=str(u.pk), plan=plan, price=old,
                                      price_version=old.version, status="active")
    _, second = _client("p02-second2@example.test")

    def go(grandfather):
        r = c.post(f"{BASE}plans/{plan.uuid}/prices/", {"interval": "month", "amount": 55000, "reason": "p",
                                                         "grandfather_existing": grandfather}, format="json")
        assert r.status_code == 201, r.content
        approvals.decide(approval_id=r.json()["data"]["approval_id"], approver=second, approve=True)
        return r.json()["data"]["price"]["version"]

    v2 = go(True)
    sub.refresh_from_db()
    assert sub.price_id == old.pk and sub.price_version == 1  # kept their price
    assert price_schedule.renewal_price(sub).pk == old.pk  # and keeps it at renewal
    v3 = go(False)
    sub.refresh_from_db()
    assert sub.price_id == old.pk and sub.price_version == 1  # nobody is moved at activation: they keep it until renewal
    assert price_schedule.renewal_price(sub).version == v3 == v2 + 1  # grandfathering off: the renewal charges the new one
    r = c.post(f"{BASE}plans/{plan.uuid}/prices/", {"interval": "month", "amount": 1, "reason": "p",
                                                     "grandfather_existing": "yes"}, format="json")
    assert r.status_code == 400


# ---- public catalogue

def test_public_catalogue_lists_only_active_addons_and_bundles():
    _seed()
    pub = APIClient().get("/api/v1/payments/catalogue/").json()["data"]
    assert pub["addons"] == [] and pub["bundles"] == []
    Package.objects.filter(slug="addon-urgent-badge").update(is_active=True)
    pub = APIClient().get("/api/v1/payments/catalogue/?audience=employer").json()["data"]
    assert [a["slug"] for a in pub["addons"]] == ["addon-urgent-badge"]
    assert pub["addons"][0]["grants"][0]["label_ar"]


def test_public_catalogue_reports_purchase_open_only_when_all_three_are_on(settings):
    from apps.core.models import FeatureFlag

    def reported():
        cache.clear()
        return APIClient().get("/api/v1/payments/catalogue/").json()["data"]["purchase"]["addons"]

    def flag(key, on):
        FeatureFlag.objects.update_or_create(key=key, defaults={"label": key, "is_enabled": on, "category": "payments"})

    settings.PAYMENTS_ENABLED = True
    flag("checkout", True)
    flag("addon_checkout", False)
    assert reported() is False
    flag("addon_checkout", True)
    assert reported() is True
    flag("checkout", False)
    assert reported() is False
    flag("checkout", True)
    settings.PAYMENTS_ENABLED = False
    assert reported() is False


def test_subject_search_and_snapshot_for_user_and_company():
    _seed()
    c, _ = _client("p02-snap@example.test")
    target = User.objects.create_user(email="needle-person@example.test", password=None, role="jobseeker")
    co = _company()
    r = c.get(BASE + "subject-search/?type=user&q=needle")
    assert [x["id"] for x in r.json()["data"]["results"]] == [str(target.pk)]
    r = c.get(BASE + "subject-search/?type=company&q=acm")
    assert r.json()["data"]["results"] == [{"id": str(co.pk), "label": "Acme"}]
    assert c.get(BASE + "subject-search/?type=user&q=n").status_code == 400
    assert c.get(BASE + "subject-search/?type=plan&q=needle").status_code == 400
    snap = c.get(f"{BASE}subject/user/{target.pk}/").json()["data"]
    assert snap["plan"] == "individual-free"
    row = {f["key"]: f for f in snap["features"]}["cover_letters"]
    # cover_letters 3 is still a suggestion nobody approved, so it limits no one; staff are told so
    assert row["value"] == -1 and row["source"] == "individual-free" and row["used"] == 0 and row["unapproved"] is True
    assert {f["key"]: f for f in snap["features"]}["saved_jobs"].get("unapproved") is None
    assert c.get(f"{BASE}subject/company/{co.pk}/").json()["data"]["plan"] == "employer-free"
    anon = APIClient()
    assert anon.get(BASE + "subject-search/?type=user&q=needle").status_code in (401, 403)

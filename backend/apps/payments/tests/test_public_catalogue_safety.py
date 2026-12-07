"""The public pricing and catalogue APIs show only what the owner approved and made live, and they are cached safely."""
import re
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core import approvals
from apps.core.models import FeatureFlag
from apps.payments import catalogue_cache, price_schedule, promotions
from apps.payments import entitlements as ent
from apps.payments import urls as payment_urls
from apps.payments.catalogue_suggested import ADMIN_SOURCE, SUGGESTED_SOURCE
from apps.payments.models import Bundle, BundleItem, Package, Plan, PlanFeature, PlanPrice, PricingSetting, StudentVerification

User = get_user_model()
pytestmark = pytest.mark.django_db
CATALOGUE = "/api/v1/payments/catalogue/"
ADMIN = "/api/v1/payments/admin/pricing/"

# Key names that must never appear in a public or customer response.
FORBIDDEN = re.compile(r"cost|margin|approv|propos|suggest|schedul|draft|internal|created_by|requested_by|decided_by|"
                       r"grandfather|valid_from|valid_to|effective|note", re.I)
FORBIDDEN_TEXT = re.compile(r"suggested|pending owner|pending_owner|internal", re.I)

# The exact public shape of the catalogue.
ALLOWED = {
    "top": {"plans", "vat", "addons", "bundles", "purchase"},
    "plan": {"slug", "name_en", "name_ar", "audience", "features", "prices"},
    "feature": {"key", "type", "period", "label_en", "label_ar", "value"},
    "price": {"interval", "amount", "currency"},
    "vat": {"rate_percent", "display_mode", "audience_override"},
    "addon": {"slug", "name_en", "name_ar", "audience", "amount", "currency", "duration_days", "grants"},
    "grant": {"key", "amount", "label_en", "label_ar"},
    "bundle": {"slug", "name_en", "name_ar", "amount", "currency", "items"},
    "item": {"package", "name_en", "quantity"},
    "purchase": {"addons"},
}


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _staff(email="cs-admin@example.test"):
    u = User.objects.create_user(email=email, password=None, role="admin")
    c = APIClient()
    c.force_authenticate(u)
    return c, u


@pytest.fixture
def world():
    """Seeded catalogue with public plans, one live price, a scheduled one, an active add-on and bundle."""
    call_command("seed_pricing_catalog", verbosity=0)
    Plan.objects.filter(slug__in=("individual-pro", "individual-free", "employer-starter")).update(is_public=True)
    pro = Plan.objects.get(slug="individual-pro")
    live = PlanPrice.objects.get(plan=pro, interval="month")
    live.is_active = True
    live.save()
    PlanPrice.objects.create(plan=pro, interval="month", amount=12900, version=2, is_active=False,
                             valid_from=timezone.now() + timedelta(days=5), approved_at=timezone.now())
    Package.objects.filter(slug="addon-urgent-badge").update(is_active=True)
    growth, _ = Package.objects.get_or_create(slug="employer-growth", defaults={"name": "Growth", "audience": "employer"})
    b = Bundle.objects.create(slug="sprint-test", name_en="Sprint", price_amount=179900, is_active=True)
    BundleItem.objects.create(bundle=b, package=growth, quantity=1)
    cache.clear()
    return {"pro": pro, "live": live}


def _keys(obj, path=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield f"{path}/{k}", k
            yield from _keys(v, f"{path}/{k}")
    elif isinstance(obj, list):
        for i in obj:
            yield from _keys(i, path)


def _strings(obj):
    if isinstance(obj, dict):
        for v in obj.values():
            yield from _strings(v)
    elif isinstance(obj, list):
        for i in obj:
            yield from _strings(i)
    elif isinstance(obj, str):
        yield obj


# ---- (1) no internal field on any public or customer GET

def _get_routes():
    out = []
    for p in payment_urls.urlpatterns:
        route = str(p.pattern)
        if route.startswith("admin/") or "<" in route or route.startswith("webhooks"):
            continue
        out.append("/api/v1/payments/" + route)
    return out


@pytest.mark.parametrize("who", ["anonymous", "customer"])
def test_no_public_or_customer_get_endpoint_leaks_an_internal_key(world, who):
    FeatureFlag.objects.update_or_create(key=promotions.FLAG, defaults={"label": "Promotions", "is_enabled": True})
    PricingSetting.objects.update_or_create(key="referral_program", defaults={"value_json": {
        **promotions.REFERRAL_DEFAULTS, "enabled": True}})
    c = APIClient()
    customer = User.objects.create_user(email="cs-customer@example.test", password=None, role="jobseeker")
    StudentVerification.objects.create(user=customer, institution="Cairo", evidence_ref="upload:" + "a" * 32 + ".pdf",
                                       status="rejected", decision_note="internal: ID looked forged")
    if who == "customer":
        c.force_authenticate(customer)
    routes = _get_routes()
    assert "/api/v1/payments/catalogue/" in routes and "/api/v1/payments/packages/" in routes
    seen = 0
    for url in routes + [CATALOGUE + "?audience=employer", CATALOGUE + "?audience=individual"]:
        r = c.get(url)
        if "json" not in r.get("Content-Type", "") or not r.content:
            continue
        body = r.json()
        for path, key in _keys(body):
            assert not FORBIDDEN.search(key), (who, url, path)
        for text in _strings(body):
            assert not FORBIDDEN_TEXT.search(text), (who, url, text)
        seen += 1
    assert seen >= 3  # the walk really read responses


def test_the_catalogue_has_exactly_the_public_fields(world):
    data = APIClient().get(CATALOGUE).json()["data"]
    assert set(data) == ALLOWED["top"]
    assert data["plans"] and data["addons"] and data["bundles"]
    for plan in data["plans"]:
        assert set(plan) == ALLOWED["plan"]
        assert all(set(f) == ALLOWED["feature"] for f in plan["features"])
        assert all(set(p) == ALLOWED["price"] for p in plan["prices"])
    assert set(data["vat"]) == ALLOWED["vat"] and set(data["purchase"]) == ALLOWED["purchase"]
    assert all(set(a) == ALLOWED["addon"] and all(set(g) == ALLOWED["grant"] for g in a["grants"]) for a in data["addons"])
    assert all(set(b) == ALLOWED["bundle"] and all(set(i) == ALLOWED["item"] for i in b["items"]) for b in data["bundles"])


def test_suggested_values_are_hidden_until_approved_everywhere_a_customer_can_see_them(world):
    pro_cells = {c["key"] for p in APIClient().get(CATALOGUE).json()["data"]["plans"] if p["slug"] == "individual-pro"
                 for c in p["features"]}
    assert "cover_letters" not in pro_cells and "career_brain" not in pro_cells  # suggested, not approved
    assert "job_search" in pro_cells  # the original catalogue values stay
    # the 402 upgrade options do not offer a plan on the strength of a suggested value
    assert ent.upgrade_options(ent.Subject("user", "1"), "cover_letters", 3) == []
    # a customer's own entitlement list leaves them out too; staff still see them
    user = User.objects.create_user(email="cs-user2@example.test", password=None, role="jobseeker")
    Plan.objects.get(slug="individual-pro")
    from apps.payments.models import Subscription
    Subscription.objects.create(subject_type="user", subject_id=str(user.pk), plan=world["pro"], status="active")
    mine = APIClient()
    mine.force_authenticate(user)
    rows = {f["key"] for s in mine.get("/api/v1/payments/entitlements/me/").json()["data"]["subjects"] for f in s["features"]}
    assert "cover_letters" not in rows and "job_search" in rows
    staff, _ = _staff()
    staff_rows = {f["key"] for f in staff.get(f"{ADMIN}subject/user/{user.pk}/").json()["data"]["features"]}
    assert "cover_letters" in staff_rows
    # after the owner approves, they appear publicly
    r = staff.post(f"{ADMIN}plans/{world['pro'].uuid}/approve-suggested/", {"reason": "owner ok"}, format="json")
    assert r.status_code == 200
    pro_cells = {c["key"] for p in APIClient().get(CATALOGUE).json()["data"]["plans"] if p["slug"] == "individual-pro"
                 for c in p["features"]}
    assert {"cover_letters", "career_brain"} <= pro_cells
    assert [o["plan"] for o in ent.upgrade_options(ent.Subject("user", "1"), "cover_letters", 3)] == ["individual-pro"]


def test_a_customer_never_sees_the_staff_note_on_a_student_request(world):
    u = User.objects.create_user(email="cs-stu@example.test", password=None, role="jobseeker")
    StudentVerification.objects.create(user=u, institution="X", status="rejected", decision_note="internal: forged")
    FeatureFlag.objects.update_or_create(key=promotions.FLAG, defaults={"label": "Promotions", "is_enabled": True})
    c = APIClient()
    c.force_authenticate(u)
    body = c.get("/api/v1/payments/student-verification/").json()["data"]["verification"]
    assert "note" not in body and "forged" not in str(body)


def test_an_add_on_made_public_carries_no_internal_description(world):
    Package.objects.filter(slug="addon-urgent-badge").update(is_active=False, description="Add-on. Suggested price, pending owner approval.")
    staff, second = _staff("cs-s1@example.test")
    _, approver = _staff("cs-s2@example.test")
    uuid = Package.objects.get(slug="addon-urgent-badge").uuid
    r = staff.patch(f"{ADMIN}addons/{uuid}/", {"is_active": True, "reason": "go"}, format="json")
    approvals.decide(approval_id=r.json()["data"]["approval_id"], approver=approver, approve=True)
    listing = APIClient().get("/api/v1/payments/packages/").json()
    assert "Suggested" not in str(listing) and "pending owner" not in str(listing)


# ---- (2) only approved and in-effect prices

def test_only_live_prices_are_public_and_a_scheduled_price_waits_for_its_date(world):
    def month_prices():
        plan = {p["slug"]: p for p in APIClient().get(CATALOGUE).json()["data"]["plans"]}["individual-pro"]
        return [p["amount"] for p in plan["prices"] if p["interval"] == "month"]

    assert month_prices() == [9900]  # the scheduled 12900 is invisible
    due = PlanPrice.objects.get(plan=world["pro"], version=2)
    # even if an inconsistent row says "active" with a future start, or an old one has ended, neither shows
    PlanPrice.objects.filter(pk=due.pk).update(is_active=True)
    catalogue_cache.invalidate()
    assert month_prices() == [9900]
    PlanPrice.objects.filter(pk=due.pk).update(is_active=False)
    PlanPrice.objects.filter(pk=world["live"].pk).update(valid_to=timezone.now() - timedelta(days=1))
    catalogue_cache.invalidate()
    assert month_prices() == []
    PlanPrice.objects.filter(pk=world["live"].pk).update(valid_to=None)
    catalogue_cache.invalidate()
    assert month_prices() == [9900]
    # on its date it goes live, and the cache does not keep serving the old price
    assert price_schedule.activate_due() == 0  # not yet
    assert month_prices() == [9900]
    PlanPrice.objects.filter(pk=due.pk).update(valid_from=timezone.now() - timedelta(minutes=1))  # the date arrives
    assert price_schedule.activate_due() == 1
    assert month_prices() == [12900]


def test_upgrade_options_also_hide_a_scheduled_price(world):
    PlanFeature.objects.filter(plan=world["pro"], feature__key="cv_tailor").update(source="", value_json=40)
    PlanPrice.objects.filter(plan=world["pro"], version=1).update(valid_to=timezone.now() - timedelta(days=1))
    options = ent.upgrade_options(ent.Subject("user", "1"), "cv_tailor", 3)
    assert options and options[0]["prices"] == []  # the only price has ended, the future one is not shown


# ---- (3) cache and headers

def test_anonymous_response_is_cached_with_an_etag_and_public_max_age(world, django_assert_num_queries):
    c = APIClient()
    first = c.get(CATALOGUE)
    assert first["Cache-Control"] == "public, max-age=60" and first["ETag"] and "Cookie" in first["Vary"]
    with django_assert_num_queries(0):  # served from the cache
        second = c.get(CATALOGUE)
    assert second.json() == first.json() and second["ETag"] == first["ETag"]
    again = c.get(CATALOGUE, HTTP_IF_NONE_MATCH=first["ETag"])
    assert again.status_code == 304 and again["ETag"] == first["ETag"]
    assert c.get(CATALOGUE, HTTP_IF_NONE_MATCH='"other"').status_code == 200
    assert c.get(CATALOGUE + "?audience=employer").json() != first.json()  # one entry per audience filter


def test_signed_in_responses_are_private_and_have_no_etag(world):
    c = APIClient()
    anon = c.get(CATALOGUE)
    with_header = c.get(CATALOGUE, HTTP_AUTHORIZATION="Bearer abc")
    c.cookies["ecareer_access"] = "abc"
    with_cookie = c.get(CATALOGUE)
    for r in (with_header, with_cookie):
        assert r["Cache-Control"] == "private, no-store" and not r.has_header("ETag")
        assert r.json() == anon.json()  # same body: it holds nothing about the user
    assert c.get(CATALOGUE, HTTP_AUTHORIZATION="Bearer abc", HTTP_IF_NONE_MATCH=anon["ETag"]).status_code == 200


def test_the_cache_key_has_no_user_data():
    catalogue_cache.invalidate()
    key = catalogue_cache.key_for("employer")
    assert re.fullmatch(r"payments:catalogue:\d+:employer", key)
    assert re.fullmatch(r"payments:catalogue:\d+:all", catalogue_cache.key_for(None))


def test_every_change_to_what_the_page_shows_clears_the_cache(world):
    staff, second = _staff("cs-inv@example.test")
    _, approver = _staff("cs-inv2@example.test")
    pro_price = lambda: [p["amount"] for pl in APIClient().get(CATALOGUE).json()["data"]["plans"]
                         if pl["slug"] == "individual-pro" for p in pl["prices"] if p["interval"] == "month"]
    assert pro_price() == [9900]
    # approval of a new price clears it at once
    r = staff.post(f"{ADMIN}plans/{world['pro'].uuid}/prices/", {"interval": "month", "amount": 11900, "reason": "x"},
                   format="json")
    assert pro_price() == [9900]  # proposed only
    approvals.decide(approval_id=r.json()["data"]["approval_id"], approver=approver, approve=True)
    assert pro_price() == [11900]
    # a matrix edit, hiding a plan and an add-on switch-off show on the next request
    staff.put(f"{ADMIN}plans/{world['pro'].uuid}/matrix/", {"values": {"saved_jobs": False}, "reason": "x"}, format="json")
    plan = {p["slug"]: p for p in APIClient().get(CATALOGUE).json()["data"]["plans"]}["individual-pro"]
    assert "saved_jobs" not in {f["key"] for f in plan["features"]}
    assert staff.patch(f"{ADMIN}plans/{world['pro'].uuid}/", {"is_public": False, "reason": "x"}, format="json").status_code == 200
    assert "individual-pro" not in {p["slug"] for p in APIClient().get(CATALOGUE).json()["data"]["plans"]}
    uuid = Package.objects.get(slug="addon-urgent-badge").uuid
    assert any(a["slug"] == "addon-urgent-badge" for a in APIClient().get(CATALOGUE).json()["data"]["addons"])
    staff.patch(f"{ADMIN}addons/{uuid}/", {"is_active": False, "reason": "x"}, format="json")
    assert not any(a["slug"] == "addon-urgent-badge" for a in APIClient().get(CATALOGUE).json()["data"]["addons"])
    PricingSetting.objects.filter(key="vat").update(value_json={"rate_percent": 14, "display_mode": "exclusive"})
    PricingSetting.objects.get(key="vat").save()
    assert APIClient().get(CATALOGUE).json()["data"]["vat"]["display_mode"] == "exclusive"

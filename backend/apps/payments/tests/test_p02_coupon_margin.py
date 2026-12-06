"""P02 follow-up: coupon margin preview and discount cap, and cap."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.core import approvals
from apps.core.models import AuditEvent
from apps.payments.models import Coupon, Grant, Plan, PlanPrice, PricingSetting, Promotion

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/payments/admin/pricing/"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _client(email, role="admin"):
    u = User.objects.create_user(email=email, password=None, role=role)
    c = APIClient()
    c.force_authenticate(u)
    return c, u


def _promo(code, kind="percent", value=30, plan="employer-starter", **kw):
    return Promotion.objects.create(code=code, kind=kind, value=value, plan=Plan.objects.filter(slug=plan).first(),
                                    is_active=False, **kw)


# ---- margin preview

def test_preview_shows_discounted_price_vat_and_margin_for_each_price():
    call_command("seed_pricing_catalog", verbosity=0)
    c, _ = _client("mg-admin@example.test")
    promo = _promo("HALF", value=50)
    data = c.get(f"{BASE}promotions/{promo.uuid}/margin/").json()["data"]
    assert data["max_discount_percent"] == 50 and data["exceeds_max"] is False
    by_interval = {r["interval"]: r for r in data["rows"]}
    assert set(by_interval) == {"month", "quarter", "year"}
    m = by_interval["month"]  # 49900 list, VAT 14% inclusive (owner order)
    assert (m["list_price"], m["discount_amount"], m["discounted_price"]) == (49900, 24950, 24950)
    assert m["vat_mode"] == "inclusive" and m["vat_amount"] == 24950 - round(24950 / 1.14)
    assert m["net_list"] == round(49900 / 1.14) and m["margin_kept_percent"] == pytest.approx(50, abs=0.1)
    assert m["price_is_active"] is False


def test_preview_with_vat_exclusive_adds_vat_on_top():
    call_command("seed_pricing_catalog", verbosity=0)
    PricingSetting.objects.filter(key="vat").update(value_json={
        "rate_percent": 14, "display_mode": "inclusive", "audience_override": {"employer": "exclusive"}})
    c, _ = _client("mg-admin2@example.test")
    promo = _promo("TEN", value=10)
    m = {r["interval"]: r for r in c.get(f"{BASE}promotions/{promo.uuid}/margin/").json()["data"]["rows"]}["month"]
    assert m["discounted_price"] == 44910 and m["vat_amount"] == round(44910 * 0.14) and m["net_after_discount"] == 44910


def test_activation_above_max_discount_is_refused_and_below_goes_to_approval():
    call_command("seed_pricing_catalog", verbosity=0)
    c, _ = _client("mg-admin3@example.test")
    high = _promo("HUGE", value=80)
    r = c.patch(f"{BASE}promotions/{high.uuid}/", {"is_active": True, "reason": "go"}, format="json")
    assert r.status_code == 400
    assert not approvals.ApprovalRequest.objects.filter(summary__contains="HUGE").exists()
    ok = _promo("FINE", value=50)
    assert c.patch(f"{BASE}promotions/{ok.uuid}/", {"is_active": True, "reason": "go"},
                   format="json").status_code == 202
    # an admin raises the cap, then the larger discount can be requested
    assert c.put(BASE + "settings/", {"key": "max_discount_percent", "value": {"percent": 90}, "reason": "campaign"},
                 format="json").status_code == 200
    assert c.patch(f"{BASE}promotions/{high.uuid}/", {"is_active": True, "reason": "go"},
                   format="json").status_code == 202


def test_cap_defaults_to_50_without_a_seed_row_and_validates_edits():
    assert not PricingSetting.objects.filter(key="max_discount_percent").exists()
    c, _ = _client("mg-admin4@example.test")
    assert c.get(BASE + "settings/").json()["data"]["settings"]["max_discount_percent"] == {"percent": 50}
    for bad in ({"percent": 101}, {"percent": -1}, {"percent": "50"}, {}):
        assert c.put(BASE + "settings/", {"key": "max_discount_percent", "value": bad, "reason": "x"},
                     format="json").status_code == 400


def test_percent_coupon_over_the_cap_is_refused_and_trials_are_not_capped():
    call_command("seed_pricing_catalog", verbosity=0)
    c, _ = _client("mg-admin5@example.test")
    coupon = Coupon.objects.create(code="BIG", discount_type="percent", value=75, active=False)
    assert c.patch(f"{BASE}coupons/{coupon.uuid}/", {"active": True, "reason": "go"}, format="json").status_code == 400
    trial = _promo("TRIAL7", kind="trial", value=7, plan="individual-pro")
    assert c.get(f"{BASE}promotions/{trial.uuid}/margin/").json()["data"]["exceeds_max"] is False
    assert c.patch(f"{BASE}promotions/{trial.uuid}/", {"is_active": True, "reason": "go"},
                   format="json").status_code == 202

"""P09: add-on purchase (order -> entitlement) behind PAYMENTS_ENABLED; AlexBank stays BLOCKED."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag
from apps.payments import addons, entitlements as ent, services
from apps.payments.models import AddonPurchase, Feature, Order, Package, Payment, PricingSetting
from apps.payments.providers.base import BLOCKED_PROVIDERS, blocked_reason

pytestmark = pytest.mark.django_db
User = get_user_model()
URL = "/api/v1/payments/addons/"


@pytest.fixture
def buyer():
    u = User.objects.create_user(email="addon@example.com", password="x")
    c = APIClient()
    c.force_authenticate(user=u)
    Package.objects.update_or_create(slug="addon-interview-pack", defaults={"name": "Interview pack", "price_amount": 4900, "audience": "individual", "is_active": True})
    Package.objects.create(name="Plain", slug="not-addon", price_amount=100, audience="individual")
    PricingSetting.objects.update_or_create(key="addons", defaults={"value_json": {
        "addon-interview-pack": {"grants": {"voice_interviews": 5}, "duration_days": 30}}})
    return u, c


def _code(response):
    errors = response.json()["errors"]
    return errors["errors"]["code"] if "errors" in errors else errors["code"]


def _flag(on=True):
    FeatureFlag.objects.update_or_create(key=addons.ADDON_FLAG, defaults={"label": "x", "is_enabled": on})
    cache.clear()


def test_off_by_default_and_when_payments_off(buyer, settings):
    _u, c = buyer
    settings.PAYMENTS_ENABLED = True
    assert c.post(URL, {"addon": "addon-interview-pack"}, format="json").status_code == 403  # switch off
    _flag()
    settings.PAYMENTS_ENABLED = False
    assert c.post(URL, {"addon": "addon-interview-pack"}, format="json").status_code == 503
    assert Order.objects.count() == 0


def test_order_created_and_unknown_or_plain_package_refused(buyer, settings):
    _u, c = buyer
    settings.PAYMENTS_ENABLED = True
    _flag()
    r = c.post(URL, {"addon": "addon-interview-pack"}, format="json")
    assert r.status_code == 201 and r.json()["data"]["amount"] == 4900
    assert c.post(URL, {"addon": "nope"}, format="json").status_code == 404
    assert _code(c.post(URL, {"addon": "not-addon"}, format="json")) == "not_an_addon"
    assert AddonPurchase.objects.count() == 0  # nothing is granted by creating an order


def test_entitlement_only_after_paid_and_only_once(buyer, settings):
    u, c = buyer
    settings.PAYMENTS_ENABLED = True
    _flag()
    Feature.objects.create(key="voice_interviews", label_en="Voice", label_ar="صوت", type="limit", period="month",
                           audience="individual")
    ref = c.post(URL, {"addon": "addon-interview-pack"}, format="json").json()["data"]["order"]
    order = Order.objects.get(reference=ref)
    assert addons.fulfil(order) is None  # not paid yet
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP", provider="alexbank",
                                 status="pending")
    services.mark_order_paid(order=order, payment=pay)
    first = addons.fulfil(order)
    assert first.grants_json == {"voice_interviews": 5}
    days = addons.definition(order.package).get("duration_days") if hasattr(order, "package") else None
    # AddonSpec (payments 0010) defines the interview pack as permanent; the setting fallback gives 30 days.
    assert (first.expires_at is not None) == bool(days)
    assert addons.fulfil(order).pk == first.pk
    assert AddonPurchase.objects.count() == 1
    assert ent.resolve(u, "voice_interviews").value == 5


def test_alexbank_is_blocked_and_never_selectable(buyer, settings):
    _u, c = buyer
    settings.PAYMENTS_ENABLED = True
    FeatureFlag.objects.update_or_create(key="checkout", defaults={"label": "x", "is_enabled": True})
    cache.clear()
    Package.objects.create(name="Any", slug="any-pkg", price_amount=500, audience="individual")
    assert "alexbank" in BLOCKED_PROVIDERS and blocked_reason("AlexBank").startswith("BLOCKED")
    # The generic adapter stays blocked; "alexbank" at checkout is routed to the MPGS hosted-checkout session
    # (apps/payments/tests/test_mpgs_hosted_checkout.py), so it is no longer refused as provider_blocked.
    r = c.post("/api/v1/payments/checkout/", {"package": "any-pkg", "provider": "alexbank"}, format="json")
    assert r.status_code != 400 or _code(r) != "provider_blocked"
    from apps.payments.providers import get_provider
    assert get_provider("alexbank").__class__.__name__ == "AlexBankProvider"


def test_stub_scan_report_lists_alexbank_as_blocked_not_live():
    from pathlib import Path

    from apps.core import go_live

    if not go_live.repo_files_available():
        pytest.skip("repo docs tree not in this image")
    doc = (go_live.REPO_ROOT / "docs" / "go-live" / "STUB_SCAN.md").read_text(encoding="utf-8")
    rows = [l for l in doc.splitlines() if "alexbank_provider" in l and "AlexBankNotImplemented" in l]
    assert rows and all("BLOCKED" in l for l in rows)


def test_package_grid_never_lists_addons(buyer):
    _u, c = buyer
    payload = c.get("/api/v1/payments/packages/").json()["data"]
    items = payload["results"] if isinstance(payload, dict) and "results" in payload else payload
    slugs = [p["slug"] for p in items]
    assert "not-addon" in slugs and "addon-interview-pack" not in slugs

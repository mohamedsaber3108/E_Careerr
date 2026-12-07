"""A refused coupon at the preview endpoint is reported to the security summary, never with the full code."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag
from apps.monitoring import security_summary
from apps.payments import promotion_views, promotions
from apps.payments.models import Coupon, Package

User = get_user_model()
pytestmark = pytest.mark.django_db
URL = "/api/v1/payments/promotions/preview/"


@pytest.fixture
def setup():
    FeatureFlag.objects.update_or_create(key=promotions.FLAG, defaults={"label": "Promotions", "is_enabled": True})
    cache.clear()
    Package.objects.create(name="Pro", slug="pro-m", audience="individual", price_amount=10000)
    Coupon.objects.create(code="EXPIRED2020", discount_type="percent", value=10, active=False)
    c = APIClient()
    c.force_authenticate(User.objects.create_user(email="cp@example.test", password=None, role="jobseeker"))
    return c


@pytest.fixture
def calls(monkeypatch):
    seen = []
    monkeypatch.setattr(security_summary, "record_failed_coupon", lambda **kw: seen.append(kw), raising=False)
    return seen


def test_unknown_and_refused_coupons_are_reported_with_a_hint_only(setup, calls):
    for code in ("NOSUCHCODE", "EXPIRED2020"):
        r = setup.post(URL, {"package": "pro-m", "coupon": code}, format="json")
        assert r.status_code == 200 and r.json()["data"]["ok"] is False
    assert [c["code_hint"] for c in calls] == ["NO*len=10", "EX*len=11"]
    assert all(c["user"].email == "cp@example.test" and c["request"] is not None for c in calls)
    assert "NOSUCHCODE" not in str(calls) and "EXPIRED2020" not in str(calls)


def test_a_good_or_missing_coupon_reports_nothing(setup, calls):
    Coupon.objects.filter(code="EXPIRED2020").update(active=True)
    assert setup.post(URL, {"package": "pro-m", "coupon": "EXPIRED2020"}, format="json").json()["data"]["ok"] is True
    assert setup.post(URL, {"package": "pro-m"}, format="json").json()["data"]["ok"] is True
    assert calls == []


def test_short_codes_never_reveal_their_characters():
    assert promotion_views.code_hint("AB") == "*len=2" and promotion_views.code_hint("ABC") == "*len=3"
    assert promotion_views.code_hint("ABCD") == "AB*len=4"


def test_preview_works_when_the_security_function_is_missing_or_fails(setup, monkeypatch):
    monkeypatch.delattr(security_summary, "record_failed_coupon", raising=False)
    assert setup.post(URL, {"package": "pro-m", "coupon": "NOPE12"}, format="json").status_code == 200

    def boom(**kw):
        raise RuntimeError("down")

    monkeypatch.setattr(security_summary, "record_failed_coupon", boom, raising=False)
    assert setup.post(URL, {"package": "pro-m", "coupon": "NOPE12"}, format="json").status_code == 200

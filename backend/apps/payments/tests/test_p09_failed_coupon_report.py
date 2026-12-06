"""P09: a refused coupon at checkout is reported to the security summary with a hint only."""
import sys
import types
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag
from apps.payments.models import Package

pytestmark = pytest.mark.django_db
User = get_user_model()


@pytest.fixture
def client(settings):
    settings.PAYMENTS_ENABLED = True
    FeatureFlag.objects.update_or_create(key="checkout", defaults={"label": "x", "is_enabled": True})
    cache.clear()
    Package.objects.create(name="Pro", slug="pro-c", price_amount=1000)
    c = APIClient()
    c.force_authenticate(user=User.objects.create_user(email="c@example.com", password="x"))
    return c


def _fake_module(recorder):
    mod = types.ModuleType("apps.monitoring.security_summary")
    mod.record_failed_coupon = recorder
    return mod


def test_refused_coupon_is_reported_without_the_code(client):
    rec = mock.Mock()
    with mock.patch.dict(sys.modules, {"apps.monitoring.security_summary": _fake_module(rec)}):
        r = client.post("/api/v1/payments/checkout/", {"package": "pro-c", "coupon": "SECRET-CODE-9"}, format="json")
    assert r.status_code == 400
    rec.assert_called_once()
    kw = rec.call_args.kwargs
    assert kw["code_hint"] == "SE…(13)" and "SECRET" not in str(kw)
    assert kw["user"].email == "c@example.com" and kw["request"] is not None


def test_no_coupon_no_report(client):
    rec = mock.Mock()
    with mock.patch.dict(sys.modules, {"apps.monitoring.security_summary": _fake_module(rec)}):
        client.post("/api/v1/payments/checkout/", {"package": "pro-c"}, format="json")
    rec.assert_not_called()


def test_works_before_the_monitoring_module_exists(client):
    with mock.patch.dict(sys.modules, {"apps.monitoring.security_summary": None}):  # import raises ImportError
        r = client.post("/api/v1/payments/checkout/", {"package": "pro-c", "coupon": "ABC"}, format="json")
    assert r.status_code == 400


def test_a_failing_recorder_does_not_change_the_answer(client):
    rec = mock.Mock(side_effect=RuntimeError("boom"))
    with mock.patch.dict(sys.modules, {"apps.monitoring.security_summary": _fake_module(rec)}):
        r = client.post("/api/v1/payments/checkout/", {"package": "pro-c", "coupon": "ABC"}, format="json")
    assert r.status_code == 400

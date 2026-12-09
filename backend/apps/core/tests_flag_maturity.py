"""ADM-06: feature maturity (concept/beta/live), the public maturity list and the flag change history."""
import json

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import RequestFactory
from django.utils import translation
from rest_framework.test import APIClient

from apps.core.admin import FeatureFlagAdmin, FeatureFlagForm
from apps.core.models import AuditEvent, FeatureFlag
from django.contrib import admin as dj_admin

User = get_user_model()
URL = "/api/v1/core/feature-maturity/"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _flag(key, on=True, maturity="live", **kw):
    return FeatureFlag.objects.create(key=key, label=key, is_enabled=on, maturity=maturity, **kw)


@pytest.mark.django_db
def test_maturity_defaults_to_live():
    assert FeatureFlag.objects.create(key="m0", label="m0").maturity == "live"


@pytest.mark.django_db
def test_maturity_labels_are_arabic():
    with translation.override("ar"):
        labels = {k: str(v) for k, v in FeatureFlag.MATURITY_CHOICES}
    assert labels["concept"] == "فكرة" and labels["beta"] == "تجريبي" and labels["live"] != "Live"


@pytest.mark.django_db
def test_public_list_has_only_enabled_flags_and_only_key_and_maturity():
    _flag("m_beta", maturity="beta", description="secret note", enabled_for_users=["u1"], enabled_percentage=0)
    _flag("m_live")
    _flag("m_off", on=False, maturity="beta")
    r = APIClient().get(URL)  # no sign-in
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["m_beta"] == "beta" and data["m_live"] == "live" and "m_off" not in data
    assert all(v in ("concept", "beta", "live") for v in data.values())
    blob = json.dumps(r.json())
    assert "secret note" not in blob and "u1" not in blob


@pytest.mark.django_db
def test_public_list_is_read_only():
    assert APIClient().post(URL, {}, format="json").status_code == 405


@pytest.mark.django_db
def test_api_maturity_change_is_audited():
    admin_user = User.objects.create_user(email="mat-admin@example.test", password=None, role="admin")
    flag = _flag("m_api")
    c = APIClient()
    c.force_authenticate(admin_user)
    r = c.patch(f"/api/v1/admin-api/feature-flags/{flag.uuid}/", {"maturity": "beta", "reason": "pilot"}, format="json")
    assert r.status_code == 200, r.content
    ev = AuditEvent.objects.get(action="flags.maturity.set")
    assert ev.target == "flag:m_api" and ev.before == {"maturity": "live"} and ev.after == {"maturity": "beta"}
    assert ev.reason == "pilot"


@pytest.mark.django_db
def test_admin_page_edit_writes_history_and_shows_it():
    staff = User.objects.create_user(email="mat-staff@example.test", password=None, role="admin")
    flag = _flag("m_page")
    ma = FeatureFlagAdmin(FeatureFlag, dj_admin.site)
    data = {
        "key": "m_page", "label": "m_page", "description": "", "is_enabled": "on", "enabled_for_users": "[]",
        "enabled_percentage": 0, "regions": "[]", "category": "", "metadata": "{}", "maturity": "beta",
    }
    form = FeatureFlagForm(data=data, instance=flag)
    assert form.is_valid(), form.errors
    req = RequestFactory().post("/admin/core/featureflag/")
    req.user = staff
    ma.save_model(req, form.instance, form, True)
    ev = AuditEvent.objects.get(action="flags.flag.change")
    assert ev.target == "flag:m_page" and ev.before == {"maturity": "live"} and ev.after == {"maturity": "beta"}
    assert "flags.flag.change" in str(ma.change_history(flag))
    assert "No changes" in str(ma.change_history(_flag("m_other")))

"""Integrations registry: read-only, permission-gated, never exposes a secret value."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import AdminRoleAssignment
from apps.jobs.models import Source
from apps.scraper.models import ScraperRun

User = get_user_model()
pytestmark = pytest.mark.django_db
URL = "/api/v1/admin-api/integrations/"
SECRETS = {
    "MPGS_API_PASSWORD": "mpgs-pass-SECRETVALUE-1",
    "ALEXBANK_API_KEY": "alex-key-SECRETVALUE-2",
    "TYPESENSE_API_KEY": "ts-key-SECRETVALUE-3",
    "EMAIL_HOST_PASSWORD": "smtp-pass-SECRETVALUE-4",
    "SENTRY_DSN": "https://SECRETVALUE5@sentry.example/1",
    "QDRANT_API_KEY": "qd-key-SECRETVALUE-6",
}


def _client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def admin():
    return User.objects.create_user(email="adm-int@example.test", password=None, role="admin")


@pytest.fixture
def nobody():
    u = User.objects.create_user(email="plain-int@example.test", password=None)
    AdminRoleAssignment.objects.create(user=u, role="content_editor")
    return u


def test_permission_needed(nobody):
    assert _client(nobody).get(URL).status_code == 403


def test_read_only(admin):
    assert _client(admin).post(URL, {}, format="json").status_code == 405


def test_lists_every_group(admin):
    rows = _client(admin).get(URL).json()["data"]["results"]
    keys = {r["key"] for r in rows}
    assert {"pay:mpgs", "pay:alexbank", "email", "redis", "typesense", "qdrant", "storage", "polly",
            "transcribe", "ai:gateway"} <= keys
    assert any(k.startswith("ats:") for k in keys)
    assert all(r["status"] in ("green", "amber", "red", "grey") for r in rows)


def test_no_secret_value_in_response(admin, monkeypatch, settings):
    for k, v in SECRETS.items():
        monkeypatch.setenv(k, v)
        setattr(settings, k, v)
    r = _client(admin).get(URL)
    assert "SECRETVALUE" not in r.content.decode()
    rows = {x["key"]: x for x in r.json()["data"]["results"]}
    assert rows["typesense"]["missing_env"] == ["TYPESENSE_HOST"] or rows["typesense"]["configured"]
    assert "TYPESENSE_API_KEY" not in rows["typesense"]["missing_env"]
    assert "MPGS_API_PASSWORD" not in rows["pay:mpgs"]["missing_env"]


def test_missing_env_names_reported(admin, monkeypatch, settings):
    monkeypatch.delenv("MPGS_MERCHANT_ID", raising=False)
    monkeypatch.setattr(settings, "MPGS_MERCHANT_ID", "", raising=False)
    row = {x["key"]: x for x in _client(admin).get(URL).json()["data"]["results"]}["pay:mpgs"]
    assert row["configured"] is False and "MPGS_MERCHANT_ID" in row["missing_env"]


def test_ats_last_success_and_error_from_runs(admin):
    s = Source.objects.create(name="Gem acme", slug="gem-acme", url="https://jobs.gem.com/acme",
                              ats_platform="gem", is_active=True, type="scraper")
    now = timezone.now()
    ScraperRun.objects.create(source=s, started_at=now - timedelta(hours=3), errors=0)
    ScraperRun.objects.create(source=s, started_at=now - timedelta(hours=1), errors=2)
    row = {x["key"]: x for x in _client(admin).get(URL).json()["data"]["results"]}["ats:gem"]
    assert row["last_success_at"] and row["last_error_at"] and row["status"] == "amber"
    assert row["last_error_at"] > row["last_success_at"]


def test_ai_credential_key_never_returned(admin):
    from apps.intelligence.models import AIProviderCredential

    c = AIProviderCredential(provider="anthropic", label="main", is_active=True)
    c.set_key("sk-ant-SECRETVALUE-ABCD")
    c.save()
    body = _client(admin).get(URL).content.decode()
    assert "SECRETVALUE" not in body and "ABCD" not in body
    assert f"ai:anthropic:{c.pk}" in body

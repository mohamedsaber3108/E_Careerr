"""AUDIT 13 baseline: readiness probe, request ids, missing-env refusal at boot."""
import logging
import os
import subprocess
import sys

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from rest_framework.test import APIClient

from apps.core import readiness, request_id, startup_checks

User = get_user_model()


# ------------------------------------------------------------------ readiness


@pytest.fixture
def broker_down(monkeypatch):
    def boom():
        raise ConnectionRefusedError("redis://:supersecret@internal-redis.example:6379/0 refused")

    monkeypatch.setattr(readiness, "check_broker", boom)
    monkeypatch.setattr(readiness, "CHECKS", tuple((n, boom if n == "celery_broker" else f) for n, f in readiness.CHECKS))


@pytest.mark.django_db
def test_liveness_stays_cheap_and_ok():
    r = APIClient().get("/health/")
    assert r.status_code == 200


@pytest.mark.django_db
def test_readiness_ok_has_a_status_per_dependency_and_no_details_for_the_public(monkeypatch):
    ok = lambda: None  # noqa: E731
    monkeypatch.setattr(readiness, "CHECKS", (("database", ok), ("cache", ok), ("celery_broker", ok)))
    r = APIClient().get("/health/ready/")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["status"] == "ready"
    assert data["checks"] == {"database": {"status": "ok"}, "cache": {"status": "ok"}, "celery_broker": {"status": "ok"}}
    assert r["Cache-Control"] == "no-store"


@pytest.mark.django_db
def test_readiness_with_broker_down_is_degraded_200_and_leaks_nothing(broker_down):
    r = APIClient().get("/health/ready/")
    assert r.status_code == 200
    body = r.content.decode()
    assert r.json()["data"]["status"] == "degraded"
    assert r.json()["data"]["checks"]["celery_broker"] == {"status": "error"}
    for leak in ("supersecret", "internal-redis", "redis://", "ConnectionRefusedError", "latency_ms"):
        assert leak not in body


@pytest.mark.django_db
def test_readiness_is_503_when_the_database_is_down(monkeypatch):
    def db_boom():
        raise RuntimeError("could not connect to server at db.internal.example port 5432")

    ok = lambda: None  # noqa: E731
    monkeypatch.setattr(readiness, "CHECKS", (("database", db_boom), ("cache", ok), ("celery_broker", ok)))
    r = APIClient().get("/health/ready/")
    assert r.status_code == 503
    assert r.json()["data"]["status"] == "unavailable"
    assert "db.internal.example" not in r.content.decode()


@pytest.mark.django_db
def test_staff_see_latency_and_the_error_class_but_never_the_message(broker_down):
    staff = User.objects.create_user(email="ready-staff@example.test", password="x", role="admin")
    c = APIClient()
    c.force_authenticate(staff)
    r = c.get("/health/ready/")
    broker = r.json()["data"]["checks"]["celery_broker"]
    assert broker["status"] == "error" and broker["error_class"] == "ConnectionRefusedError" and "latency_ms" in broker
    body = r.content.decode()
    assert "supersecret" not in body and "internal-redis" not in body


@pytest.mark.django_db
def test_a_normal_user_gets_the_public_view(broker_down):
    u = User.objects.create_user(email="ready-user@example.test", password="x")
    c = APIClient()
    c.force_authenticate(u)
    assert "latency_ms" not in c.get("/health/ready/").content.decode()


# ------------------------------------------------------------------ request ids


@pytest.mark.django_db
def test_a_request_id_is_made_when_none_is_sent():
    r = APIClient().get("/health/")
    rid = r["X-Request-ID"]
    assert len(rid) == 32 and rid.isalnum()


@pytest.mark.django_db
def test_a_safe_incoming_request_id_is_echoed():
    r = APIClient().get("/health/", HTTP_X_REQUEST_ID="abc-123_DEF.456")
    assert r["X-Request-ID"] == "abc-123_DEF.456"


@pytest.mark.django_db
@pytest.mark.parametrize("bad", ["x" * 65, "has space", "line\nbreak", "semi;colon", "<script>", "", "ünï"])
def test_an_unsafe_incoming_request_id_is_replaced(bad):
    assert request_id.clean_request_id(bad) is None
    if "\n" in bad or not bad:
        return  # not sendable as a header by the test client
    r = APIClient().get("/health/", HTTP_X_REQUEST_ID=bad)
    assert r["X-Request-ID"] != bad and len(r["X-Request-ID"]) == 32


def test_64_characters_is_the_limit():
    assert request_id.clean_request_id("a" * 64) == "a" * 64
    assert request_id.clean_request_id("a" * 65) is None


@pytest.mark.django_db
def test_the_id_reaches_log_records_through_the_filter():
    flt = request_id.RequestIdFilter()
    seen = {}

    class Grab(logging.Handler):
        def emit(self, record):
            seen["id"] = getattr(record, "request_id", None)

    handler = Grab()
    handler.addFilter(flt)
    log = logging.getLogger("apps.core.tests_baseline_ops")
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    try:
        mw = request_id.RequestIdMiddleware(lambda req: (log.info("inside request"), __import__("django.http").http.HttpResponse("x"))[1])
        from django.test import RequestFactory

        resp = mw(RequestFactory().get("/x", HTTP_X_REQUEST_ID="trace-777"))
        assert resp["X-Request-ID"] == "trace-777" and seen["id"] == "trace-777"
        log.info("outside request")
        assert seen["id"] == "-"
    finally:
        log.removeHandler(handler)


def test_the_logging_config_uses_the_filter_and_shows_the_id():
    from django.conf import settings

    assert settings.LOGGING["filters"]["request_id"]["()"] == "apps.core.request_id.RequestIdFilter"
    for name in ("console", "file", "json_console"):
        assert "request_id" in settings.LOGGING["handlers"][name]["filters"]
    assert "{request_id}" in settings.LOGGING["formatters"]["verbose"]["format"]
    assert "apps.core.request_id.RequestIdMiddleware" in settings.MIDDLEWARE[:2]  # right after the gzip wrapper


# ------------------------------------------------------------------ missing env at boot

GOOD = {"SECRET_KEY": "k" * 50, "DATABASE_URL": "postgres://u:p@h/db", "FIELD_ENCRYPTION_KEY": "abc", "ALLOWED_HOSTS": "example.com"}


@pytest.mark.parametrize("name", startup_checks.REQUIRED_PRODUCTION_ENV)
def test_each_missing_name_is_reported(name):
    env = {k: v for k, v in GOOD.items() if k != name}
    assert startup_checks.missing_required_env(lambda n: env.get(n, "")) == [name]


def test_all_present_is_fine():
    startup_checks.assert_required_env_in_production(lambda n: GOOD[n])


@pytest.mark.parametrize("secret", ["", "change-me-in-production-please", "short"])
def test_a_placeholder_or_short_secret_key_counts_as_missing(secret):
    env = dict(GOOD, SECRET_KEY=secret)
    assert startup_checks.missing_required_env(lambda n: env[n]) == ["SECRET_KEY"]


def test_the_error_names_variables_but_never_values():
    env = dict(GOOD, DATABASE_URL="", SECRET_KEY="short-secret-value-123")
    with pytest.raises(ImproperlyConfigured) as e:
        startup_checks.assert_required_env_in_production(lambda n: env[n])
    msg = str(e.value)
    assert "DATABASE_URL" in msg and "SECRET_KEY" in msg
    assert "short-secret-value-123" not in msg and "postgres://" not in msg


def _boot_production(overrides: dict, drop=()):
    env = {k: v for k, v in os.environ.items() if k not in drop}
    env.update({"DATABASE_URL": "sqlite:///x.db", "SECRET_KEY": "x" * 50, "ALLOWED_HOSTS": "example.com"})
    from cryptography.fernet import Fernet

    env["FIELD_ENCRYPTION_KEY"] = Fernet.generate_key().decode()
    env.update(overrides)
    code = "import importlib; importlib.import_module('config.settings.production'); print('LOADED')"
    return subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120, cwd=str(__import__("pathlib").Path(__file__).resolve().parents[2]))


@pytest.mark.parametrize("name", ["SECRET_KEY", "DATABASE_URL", "ALLOWED_HOSTS"])
def test_production_settings_refuse_to_load_when_a_required_name_is_missing(name):
    r = _boot_production({name: ""})
    assert "LOADED" not in r.stdout
    assert name in r.stderr


@pytest.mark.parametrize("var,value", [("AI_USE_MOCK", "true"), ("PAYMENTS_USE_MOCK", "1"), ("ALEXBANK_ALLOW_MOCK", "true"),
                                       ("PAYMENT_PROVIDER", "alexbank_mock"), ("AI_PROVIDER", "mock")])
def test_production_settings_refuse_a_mock_provider(var, value):
    r = _boot_production({var: value})
    assert "LOADED" not in r.stdout
    assert var in r.stderr


def test_production_settings_load_with_everything_set():
    r = _boot_production({})
    assert "LOADED" in r.stdout, r.stderr[-600:]

"""Go-live rule 4 and spec 01b task 1: production refuses to start with a mock or a bad encryption key."""
import subprocess
import sys

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings

from apps.core import startup_checks


@override_settings(DEBUG=False)
@pytest.mark.parametrize("name", startup_checks.MOCK_SWITCHES)
def test_a_mock_switch_stops_startup_when_debug_is_off(monkeypatch, name):
    monkeypatch.setenv(name, "true")
    with pytest.raises(ImproperlyConfigured) as e:
        startup_checks.assert_no_mock_providers_in_production()
    assert name in str(e.value)


@override_settings(DEBUG=True)
def test_a_mock_switch_is_fine_in_development(monkeypatch):
    monkeypatch.setenv("ALEXBANK_ALLOW_MOCK", "true")
    startup_checks.assert_no_mock_providers_in_production()


@override_settings(DEBUG=False)
def test_no_switch_no_problem(monkeypatch):
    for n in startup_checks.MOCK_SWITCHES:
        monkeypatch.delenv(n, raising=False)
    startup_checks.assert_no_mock_providers_in_production()


def _load_production_settings(env_key: str | None) -> subprocess.CompletedProcess:
    import os

    env = {k: v for k, v in os.environ.items() if k != "FIELD_ENCRYPTION_KEY"}
    env.update({"DATABASE_URL": "sqlite:///x.db", "SECRET_KEY": "x" * 50, "ALLOWED_HOSTS": "localhost"})
    env.pop("NUM_PROXIES", None)  # not required: production defaults to 1
    if env_key is not None:
        env["FIELD_ENCRYPTION_KEY"] = env_key
    code = "import importlib; importlib.import_module('config.settings.production'); print('LOADED')"
    return subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)


@pytest.mark.parametrize("bad", [None, "", "not-a-key"])
def test_production_settings_refuse_a_missing_or_bad_encryption_key(bad):
    r = _load_production_settings(bad)
    assert "LOADED" not in r.stdout
    assert "FIELD_ENCRYPTION_KEY" in r.stderr


def test_production_settings_load_with_a_valid_key():
    from cryptography.fernet import Fernet

    r = _load_production_settings(Fernet.generate_key().decode())
    assert "LOADED" in r.stdout, r.stderr[-500:]

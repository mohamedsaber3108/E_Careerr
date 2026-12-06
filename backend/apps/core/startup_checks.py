"""Go-live startup checks (spec 01b task 1, spec 10)."""
import os

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

# Environment switches that turn a test double on. Add new ones here.
MOCK_SWITCHES = ("ALEXBANK_ALLOW_MOCK", "PAYMENTS_USE_MOCK", "AI_USE_MOCK", "EMAIL_USE_MOCK")


# Names of environment variables that choose a provider. A value containing "mock" selects a test double.
MOCK_PROVIDER_VARS = ("PAYMENT_PROVIDER", "PAYMENTS_PROVIDER", "DEFAULT_PAYMENT_PROVIDER", "AI_PROVIDER", "AI_GATEWAY_PROVIDER")

# Environment variable NAMES production cannot start without (values are never printed).
REQUIRED_PRODUCTION_ENV = ("SECRET_KEY", "DATABASE_URL", "FIELD_ENCRYPTION_KEY", "ALLOWED_HOSTS")
# SECRET_KEY placeholder used by base settings for development: it counts as missing in production.
_INSECURE_SECRET_KEYS = {"change-me-in-production-please", "change-me", "changeme", "secret"}


def mock_switches_on() -> list[str]:
    on = [k for k in MOCK_SWITCHES if str(os.environ.get(k, "")).strip().lower() in ("1", "true", "yes", "on")]
    on += [f"{k}={os.environ[k]}" for k in MOCK_PROVIDER_VARS if "mock" in str(os.environ.get(k, "")).lower()]
    return on


def missing_required_env(lookup=None) -> list[str]:
    """Names from REQUIRED_PRODUCTION_ENV that are unset, empty or (for SECRET_KEY) a development placeholder.

    ``lookup(name) -> str`` defaults to python-decouple's ``config`` (process environment, then the .env file that
    decouple itself loads), so a deployment that uses a .env file is judged the same way settings are.
    """
    if lookup is None:
        from decouple import config

        def lookup(name):
            return str(config(name, default="") or "")

    missing = []
    for name in REQUIRED_PRODUCTION_ENV:
        value = str(lookup(name) or "").strip()
        if not value or (name == "SECRET_KEY" and (value.lower() in _INSECURE_SECRET_KEYS or len(value) < 32)):
            missing.append(name)
    return missing


def assert_required_env_in_production(lookup=None) -> None:
    """Fail loudly, naming only the variables, when production lacks a required setting."""
    missing = missing_required_env(lookup)
    if missing:
        raise ImproperlyConfigured(
            "Production will not start: set these environment variables (names only, values are never logged): "
            + ", ".join(missing)
            + ". SECRET_KEY must be at least 32 characters and not a placeholder."
        )


def assert_no_mock_providers_in_production_env() -> None:
    """Same refusal for the production settings module itself (settings are not configured yet there)."""
    on = mock_switches_on()
    if on:
        raise ImproperlyConfigured(
            "A mock provider is selected in the environment: " + ", ".join(k.split("=")[0] for k in on)
            + ". Remove it from the server environment. Production will not start with test doubles."
        )


def assert_no_mock_providers_in_production() -> None:
    if settings.DEBUG:
        return
    on = mock_switches_on()
    if on:
        raise ImproperlyConfigured(
            "A mock provider switch is on while DEBUG is off: " + ", ".join(k.split("=")[0] for k in on)
            + ". Remove it from the server environment. Production will not start with test doubles."
        )

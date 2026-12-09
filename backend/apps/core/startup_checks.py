"""Go-live startup checks (spec 01b task 1, spec 10)."""
import logging
import os

from django.conf import settings
from django.core.checks import Tags, register
from django.core.checks import Warning as CheckWarning
from django.core.exceptions import ImproperlyConfigured

# Environment switches that turn a test double on. Add new ones here.
MOCK_SWITCHES = ("ALEXBANK_ALLOW_MOCK", "PAYMENTS_USE_MOCK", "AI_USE_MOCK", "EMAIL_USE_MOCK")


# Names of environment variables that choose a provider. A value containing "mock" selects a test double.
MOCK_PROVIDER_VARS = ("PAYMENT_PROVIDER", "PAYMENTS_PROVIDER", "DEFAULT_PAYMENT_PROVIDER", "AI_PROVIDER", "AI_GATEWAY_PROVIDER")

# Environment variable NAMES production cannot start without (values are never printed).
REQUIRED_PRODUCTION_ENV = ("SECRET_KEY", "DATABASE_URL", "FIELD_ENCRYPTION_KEY", "ALLOWED_HOSTS")
# Known development placeholder values for SECRET_KEY (the base settings default is the first). A placeholder counts
# as MISSING in production; a merely short key is only WEAK (warning), because the live .env cannot be inspected
# before deploy and a hard stop there would take the site down.
_INSECURE_SECRET_KEYS = {"change-me-in-production-please", "change-me", "changeme", "secret", "your-secret-key-here"}
_INSECURE_SECRET_PREFIXES = ("django-insecure-",)
MIN_SECRET_KEY_LENGTH = 32

OK, MISSING, WEAK = "OK", "MISSING", "WEAK"


def mock_switches_on() -> list[str]:
    on = [k for k in MOCK_SWITCHES if str(os.environ.get(k, "")).strip().lower() in ("1", "true", "yes", "on")]
    on += [f"{k}={os.environ[k]}" for k in MOCK_PROVIDER_VARS if "mock" in str(os.environ.get(k, "")).lower()]
    return on


def _default_lookup():
    from decouple import config

    def lookup(name):
        return str(config(name, default="") or "")

    return lookup


def env_status(lookup=None) -> dict[str, str]:
    """OK, MISSING or WEAK for each name in REQUIRED_PRODUCTION_ENV. Never returns or logs a value.

    MISSING: unset, empty, or a known development placeholder (SECRET_KEY).
    WEAK: present but SECRET_KEY is shorter than 32 characters or starts with ``django-insecure-``
    (warning only for this release, because the live .env was not inspected; make it MISSING in a later release).
    ``lookup(name) -> str`` defaults to python-decouple's ``config`` (process environment, then the .env file that
    decouple itself loads), so a deployment that uses a .env file is judged the same way settings are.
    """
    lookup = lookup or _default_lookup()
    out = {}
    for name in REQUIRED_PRODUCTION_ENV:
        value = str(lookup(name) or "").strip()
        if not value:
            out[name] = MISSING
        elif name == "SECRET_KEY" and value.lower() in _INSECURE_SECRET_KEYS:
            out[name] = MISSING
        elif name == "SECRET_KEY" and (len(value) < MIN_SECRET_KEY_LENGTH or value.lower().startswith(_INSECURE_SECRET_PREFIXES)):
            out[name] = WEAK
        else:
            out[name] = OK
    return out


def missing_required_env(lookup=None) -> list[str]:
    """Names that are unset, empty or a development placeholder. These stop production from starting."""
    return [n for n, st in env_status(lookup).items() if st == MISSING]


def weak_env(lookup=None) -> list[str]:
    """Names that are present but weak. These only warn."""
    return [n for n, st in env_status(lookup).items() if st == WEAK]


def assert_required_env_in_production(lookup=None) -> None:
    """Fail loudly, naming only the variables, when production lacks a required setting. Weak values only warn."""
    status = env_status(lookup)
    missing = [n for n, st in status.items() if st == MISSING]
    if missing:
        raise ImproperlyConfigured(
            "Production will not start: set these environment variables (names only, values are never logged): "
            + ", ".join(missing)
            + ". A development placeholder value counts as missing."
        )
    weak = [n for n, st in status.items() if st == WEAK]
    if weak:
        logging.getLogger(__name__).warning(
            "Weak production environment: %s is set but weak (shorter than %d characters, or a django-insecure- value). "
            "Start continues; rotate it at the next maintenance window.",
            ", ".join(weak), MIN_SECRET_KEY_LENGTH,
        )


@register(Tags.security)
def check_secret_key_strength(app_configs, **kwargs):
    """Django system check: SECRET_KEY shorter than 32 characters is a warning, never an error."""
    if settings.DEBUG or len(str(settings.SECRET_KEY)) >= MIN_SECRET_KEY_LENGTH:
        return []
    return [
        CheckWarning(
            f"SECRET_KEY is shorter than {MIN_SECRET_KEY_LENGTH} characters.",
            hint="Set a longer random SECRET_KEY in the server environment at the next maintenance window.",
            id="core.W001",
        )
    ]


def assert_no_mock_providers_in_production_env() -> None:
    """Same refusal for the production settings module itself (settings are not configured yet there)."""
    on = mock_switches_on()
    if on:
        raise ImproperlyConfigured(
            "A mock provider is selected in the environment: " + ", ".join(k.split("=")[0] for k in on)
            + ". Remove it from the server environment. Production will not start with test doubles."
        )


# Settings modules meant for a developer machine only (DEBUG is True in each).
DEV_ONLY_SETTINGS_MODULES = ("config.settings.development", "config.settings.e2e")


def assert_dev_settings_not_in_production() -> None:
    """SEC-20: refuse to start when a dev-only settings module is loaded while DEBUG is off."""
    module = str(getattr(settings, "SETTINGS_MODULE", "") or "")
    if not settings.DEBUG and module in DEV_ONLY_SETTINGS_MODULES:
        raise ImproperlyConfigured(
            f"The development settings module {module} is loaded while DEBUG is off. "
            "Set DJANGO_SETTINGS_MODULE=config.settings.production on the server."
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

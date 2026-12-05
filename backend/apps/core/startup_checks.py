"""Go-live startup checks (spec 01b task 1, spec 10)."""
import os

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

# Environment switches that turn a test double on. Add new ones here.
MOCK_SWITCHES = ("ALEXBANK_ALLOW_MOCK", "PAYMENTS_USE_MOCK", "AI_USE_MOCK", "EMAIL_USE_MOCK")


def mock_switches_on() -> list[str]:
    return [k for k in MOCK_SWITCHES if str(os.environ.get(k, "")).strip().lower() in ("1", "true", "yes", "on")]


def assert_no_mock_providers_in_production() -> None:
    if settings.DEBUG:
        return
    on = mock_switches_on()
    if on:
        raise ImproperlyConfigured(
            "A mock provider switch is on while DEBUG is off: " + ", ".join(on)
            + ". Remove it from the server environment. Production will not start with test doubles."
        )

"""
E2E settings — used ONLY to run a real local Django dev server for the
Playwright browser E2E pass (acceptance-pass item 5). Forces a dedicated
SQLite database file so this never touches the shared dev Postgres
container (`usam-postgres` / `ecareer_dev`) other work in this repo may
depend on. Not used anywhere else; not referenced by any deploy config.
"""
from .base import *  # noqa: F401, F403

DEBUG = True
ALLOWED_HOSTS = ["*"]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db_e2e.sqlite3",  # noqa: F405
    }
}

# Payments for the browser e2e (frontend/e2e/payments-gating.spec.ts): switched on here only, with the DEBUG-only
# test gateway standing in for the card gateway. Neither value exists in production settings.
PAYMENTS_ENABLED = True
PAYMENTS_E2E_GATEWAY = "alexbank_mock"

EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = "noreply@usam.dev"
CORS_ALLOW_ALL_ORIGINS = True
# The browser tests open /admin/ through the Vite dev server's proxy, so the form posts carry the Vite origin.
# Without these, Django's CSRF Origin check refuses every admin sign-in (CI has no .env to supply them).
CSRF_TRUSTED_ORIGINS = [
    *globals().get("CSRF_TRUSTED_ORIGINS", []),
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "http://localhost:8080",
]

# Every browser test comes from one IP and shares the Redis throttle cache, so the
# production budgets (anon 30/min, auth 10/min) turn a busy suite into 429s: sign-up
# stays on /login and pages load without data. Raise them for this test stack only.
REST_FRAMEWORK = {  # noqa: F405
    **REST_FRAMEWORK,  # noqa: F405
    "DEFAULT_THROTTLE_RATES": {
        **REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"],  # noqa: F405
        "anon": "10000/minute",
        "user": "10000/minute",
        "burst": "1000/second",
        "auth": "1000/minute",
        "legal_public": "10000/minute",
        "analytics_events": "10000/minute",
    },
}
ACCOUNT_EMAIL_VERIFICATION = "none"

# Redis is available locally on the host-mapped port of the existing
# `usamhub-dev-redis` dev container (0.0.0.0:6380->6379/tcp) rather than
# the in-container default of 6379 — used for DRF throttle caching and the
# Channels layer during this E2E run only.
CACHES["default"]["LOCATION"] = "redis://localhost:6380/1"  # noqa: F405
CELERY_BROKER_URL = "redis://localhost:6380/0"  # noqa: F405
CELERY_RESULT_BACKEND = "redis://localhost:6380/0"  # noqa: F405
CHANNEL_LAYERS["default"]["CONFIG"]["hosts"] = ["redis://localhost:6380/0"]  # noqa: F405
# Celery tasks run synchronously in-process for this local E2E run — no
# worker process needs to be started just to exercise the legal/privacy UI.
CELERY_ALWAYS_EAGER = True
CELERY_TASK_ALWAYS_EAGER = True

# Journey specs (frontend/e2e/journey-*.spec.ts): no ClamAV daemon runs here, so the CV scan must not block the
# upload, and the staff two-step rule is ON so the "admin without MFA is blocked" journey is real.
CLAMAV_FAIL_CLOSED = False
ADMIN_MFA_REQUIRED = True

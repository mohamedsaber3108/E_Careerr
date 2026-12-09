"""
Test settings — fast, in-memory, no throttling.
"""
import os

from .base import *  # noqa: F401, F403

# Tests must never reach a real cloud service. On a cloud host the SDK would
# otherwise pick up the machine's own role from the instance metadata service.
os.environ["AWS_EC2_METADATA_DISABLED"] = "true"

DEBUG = True
ALLOWED_HOSTS = ["*"]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

# No email sending in tests
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

# Disable throttling in tests
REST_FRAMEWORK["DEFAULT_THROTTLE_CLASSES"] = []  # noqa: F405
REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"] = {"auth": None, "burst": None, "admin_exports": None, "analytics_events": None, "json_resume_preview": None}  # noqa: F405
REST_FRAMEWORK["TEST_REQUEST_DEFAULT_FORMAT"] = "json"  # noqa: F405

# No email verification in tests
ACCOUNT_EMAIL_VERIFICATION = "none"

# Faster password hashing in tests
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]

CORS_ALLOW_ALL_ORIGINS = True

# Use in-memory cache (no Redis dependency in tests)
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    }
}

# Disable Celery task execution (no Redis/broker needed)
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True

# Scraper politeness: no real waiting in tests.
SCRAPER_MIN_INTERVAL_SECONDS = 0

# Tests do not build the hashed static manifest; admin pages need plain static storage.
STATICFILES_STORAGE = "django.contrib.staticfiles.storage.StaticFilesStorage"

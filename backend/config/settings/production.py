"""
Production settings — DEBUG=False, PostgreSQL, SMTP email, full security.
"""
from .base import *  # noqa: F401, F403
from decouple import config
import dj_database_url

DEBUG = False

# ── Required environment (names only in the error), and no test doubles, before anything else loads ──
from apps.core import startup_checks as _startup_checks  # noqa: E402

_startup_checks.assert_required_env_in_production()
_startup_checks.assert_no_mock_providers_in_production_env()

# Staff sign in with TOTP in production (spec 01 task 2). Break-glass: set
# ADMIN_MFA_REQUIRED=false in the server env, then restart.
ADMIN_MFA_REQUIRED = config("ADMIN_MFA_REQUIRED", default=True, cast=bool)

# ── Go-live guard (spec 01b): encrypted fields (AI key, MFA secrets) need a valid key ──
from django.core.exceptions import ImproperlyConfigured  # noqa: E402

try:
    from cryptography.fernet import Fernet as _Fernet  # noqa: E402

    _Fernet(FIELD_ENCRYPTION_KEY.encode() if isinstance(FIELD_ENCRYPTION_KEY, str) else FIELD_ENCRYPTION_KEY)  # noqa: F405
except Exception as _exc:
    raise ImproperlyConfigured(
        "FIELD_ENCRYPTION_KEY is missing or not a valid Fernet key. Production will not start without it. "
        "Create one with: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\" "
        "and put it in the server environment (never in git)."
    ) from _exc

# ── Client address for request limits ────────────────────────────────────────
# The number of reverse proxies in front of Django must be stated, not guessed: nginx alone is 1, Cloudflare
# plus nginx is 2, none is 0. A wrong number puts many users in one limit bucket (too high a count of hops
# trusts a caller-supplied address, too low a count uses the proxy's own address).
_num_proxies = config("NUM_PROXIES", default="")
if str(_num_proxies).strip() not in {"0", "1", "2", "3"}:
    raise ImproperlyConfigured(
        "NUM_PROXIES must be set in the server environment to the number of reverse proxies in front of Django "
        "(0, 1, 2 or 3): 1 behind nginx alone, 2 behind Cloudflare plus nginx. Production will not start without it."
    )
REST_FRAMEWORK["NUM_PROXIES"] = int(_num_proxies)  # noqa: F405

# ── Database ─────────────────────────────────────────────────────────────────
DATABASES = {
    "default": dj_database_url.parse(
        config("DATABASE_URL"),
        conn_max_age=600,
        ssl_require=False,
    )
}

# ── Email ─────────────────────────────────────────────────────────────────────
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = config("EMAIL_HOST", default="smtp.gmail.com")
EMAIL_PORT = config("EMAIL_PORT", default=587, cast=int)
EMAIL_USE_TLS = True
EMAIL_HOST_USER = config("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = config("EMAIL_HOST_PASSWORD", default="")
DEFAULT_FROM_EMAIL = config("DEFAULT_FROM_EMAIL", default="noreply@usam.jobs")

# ── Security ─────────────────────────────────────────────────────────────────
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
X_FRAME_OPTIONS = "DENY"

# ── Rate limits and uploads (AUDIT.md section 9) ─────────────────────────────
# nginx is the one trusted proxy: DRF takes the client address nginx appended to X-Forwarded-For, so a
# forged header cannot reset an anonymous throttle (without this DRF keys on the whole header string).
REST_FRAMEWORK["NUM_PROXIES"] = 1  # noqa: F405
# Body size caps. File parts above 2.5 MB spool to a temp file instead of memory; per-view checks
# (MAX_UPLOAD_SIZE, upload_validator) then enforce the file size, and nginx client_max_body_size must match.
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 2_621_440

# ── Logging (add file handler in prod) ───────────────────────────────────────
import os
LOG_DIR = BASE_DIR / "logs"  # noqa: F405
os.makedirs(LOG_DIR, exist_ok=True)

LOGGING["root"]["handlers"] = ["console", "file"]  # noqa: F405
LOGGING["loggers"]["django"]["handlers"] = ["console", "file"]  # noqa: F405
LOGGING["loggers"]["apps"]["handlers"] = ["console", "file"]  # noqa: F405

# ── Override SSL redirect — nginx handles SSL termination ─────────────────────
SECURE_SSL_REDIRECT = False
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

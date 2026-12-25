"""
Base settings shared across all environments.
"""
import os
from pathlib import Path
from decouple import config, Csv

BASE_DIR = Path(__file__).resolve().parent.parent.parent

# ── Security ────────────────────────────────────────────────────────────────
SECRET_KEY = config("SECRET_KEY", default="change-me-in-production-please")
DEBUG = False
ALLOWED_HOSTS = config("ALLOWED_HOSTS", default="localhost,127.0.0.1", cast=Csv())

# ── Application Definition ──────────────────────────────────────────────────
INSTALLED_APPS = [
    # Daphne - must be BEFORE django.contrib.staticfiles
    "daphne",
    # Unfold admin - must be BEFORE django.contrib.admin
    "unfold",
    "unfold.contrib.filters",
    "unfold.contrib.forms",
    "unfold.contrib.import_export",
    # Django built-ins
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sites",
    # Third-party
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "django_filters",
     "drf_spectacular",
     "import_export",
     "allauth",
     "allauth.account",
     "allauth.socialaccount",
     "allauth.socialaccount.providers.google",
    # Project apps
    "apps.core",
    # Monitoring & Observability
    "apps.monitoring",
    "apps.accounts",
    "apps.jobs",
    "apps.users",
    "apps.analytics",
    "apps.ads",
    # New apps for Phase 1A
    "apps.rashid",
    "apps.emails",
    "apps.employers",
    # Phase 1B - Scraper
    "apps.scraper",
    # Phase 2A - Profiles
    "apps.profiles",
    # Phase 1 - Search
    "apps.search",
    # Phase 1 - Verification
    "apps.verification",
    # Phase 1 - Skills Taxonomy
    "apps.skills",
    # Phase 1 - Event System
    "apps.events",
    # Phase 1 - AI Intelligence
    "apps.intelligence",
    # Phase 1 - Vector Search
    "apps.vectors",
    # Phase 2 - Career Intelligence
    "apps.career",
    # Phase 3 - Salary Intelligence
    "apps.salary",
    # Phase 3 - Assessment Platform
    "apps.assessment",
    # Phase 4 - Interviews App
    "apps.interviews",
    # Phase 4 - Notifications
    "apps.notifications",
    # Phase 4 - Resume Builder
    "apps.resume",
    # Financial core — payments, ledger, billing
    "apps.payments",
    # Legal, Privacy, Consent & Admin Legal Control Plane
    "apps.legal",
    # Outreach domain scaffolding (Task #15) — DRY_RUN only, no real send path
    "apps.outreach",
    # Celery Beat
    "django_celery_beat",
    # WebSocket support (Phase 2B)
    "channels",
]

MIDDLEWARE = [
    # AUDIT 13: first, so every response (even a 403 from a later layer) carries X-Request-ID.
    "apps.core.request_id.RequestIdMiddleware",
    "django.middleware.security.SecurityMiddleware",
    # CAR-ADM-03: early, so 403s from CORS, Common and CSRF still pass through it.
    "apps.core.audit.AuditMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "apps.core.admin_security.AdminIPAllowlistMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "apps.core.admin_locale.AdminLocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    # Content-Security-Policy: Report-Only unless CSP_ENFORCE is on (SEC-14); see apps/core/csp_middleware.py.
    "apps.core.csp_middleware.ContentSecurityPolicyMiddleware",
    # Spec 07: a request that fails (4xx, 5xx, exception) gives back the plan units it took.
    "apps.payments.entitlement_refund.RefundOnFailureMiddleware",
    # Private API answers are never stored by a browser or a shared cache (AUDIT.md 12.10).
    "apps.core.middleware.cache_headers.PrivateApiCacheControlMiddleware",
]

# SEC-14: False sends the policy as Content-Security-Policy-Report-Only; True enforces it. Flip only after
# `manage.py csp_report_summary` shows no unexpected blocked origins.
CSP_ENFORCE = config("CSP_ENFORCE", default=False, cast=bool)
# Cookie flags written out so a Django default change cannot loosen them (Secure is set in production.py).
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"

# Monthly and yearly plan allowances reset at midnight in this zone (not UTC).
BILLING_TIME_ZONE = config("BILLING_TIME_ZONE", default="Africa/Cairo")

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.csp_middleware.csp_nonce",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# ── Auth ─────────────────────────────────────────────────────────────────────
AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]

SITE_ID = 1

# ── DRF ─────────────────────────────────────────────────────────────────────
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.accounts.cookie_auth.CookieJWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_RENDERER_CLASSES": [
        "apps.core.renderers.CustomJSONRenderer",
    ],
    "EXCEPTION_HANDLER": "apps.core.exceptions.custom_exception_handler",
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.StandardPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "apps.core.filters.SafeOrderingFilter",
        "rest_framework.filters.SearchFilter",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "30/minute",      # Anonymous: 30 requests per minute
        "user": "100/minute",     # Authenticated: 100 requests per minute
        "burst": "10/second",     # Burst protection: 10 per second
        "auth": "10/minute",      # Auth endpoints: 10 per minute
        "admin_exports": "5/hour",  # Controlled exports: 5 per hour per staff user (spec 01 task 8)
        # Public legal/privacy reads (policy text, cookie categories, AI
        # disclosures, legal-entity facts, processor/transfer registers).
        # Found during the 2026-09-21 browser-E2E pass: the shared 30/min
        # anon budget above is consumed by ALL anonymous traffic on a page
        # (job search calls, cookie-consent recording, etc.), so a visitor
        # casually reading a handful of /legal/<slug> pages could exhaust
        # it and see a public legal disclosure become "couldn't be loaded"
        # — unacceptable for pages that must always be accessible. This
        # scope is deliberately generous and applied only to genuinely
        # public, read-mostly legal endpoints (never to anything that
        # mutates state, which still shares the normal anon/auth budgets).
        "legal_public": "120/minute",
        # Client product-event batches (analytics/events/). Each event in a batch counts as one hit.
        "analytics_events": "60/minute",
        # JSON Resume import preview (resume/json_resume): parses and diffs a user-supplied document. [SHC-07]
        "json_resume_preview": "20/minute",
    },
    # How many reverse proxies sit in front of Django (nginx = 1). DRF then takes the client address from the
    # right-hand end of X-Forwarded-For, which the proxy wrote. With this unset, a caller could send any
    # X-Forwarded-For and get a fresh anonymous limit bucket every time (login and register limits included).
    "NUM_PROXIES": config("NUM_PROXIES", default=1, cast=int),
}

# ── JWT ──────────────────────────────────────────────────────────────────────
from datetime import timedelta

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "ALGORITHM": "HS256",
    "SIGNING_KEY": SECRET_KEY,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "AUTH_TOKEN_CLASSES": ("rest_framework_simplejwt.tokens.AccessToken",),
}

# ── Auth cookies (spec 09 task 3) ────────────────────────────────────────────
# Off by default: the browser keeps tokens in localStorage and sends a Bearer header, as before.
# On: login, register and MFA sign-in set the access and refresh tokens as httpOnly cookies and
# leave them out of the JSON body. Cookie-authenticated unsafe requests also need the Django CSRF
# token in the X-CSRFToken header. A request with an Authorization header is always accepted.
AUTH_COOKIE_MODE = config("AUTH_COOKIE_MODE", default=False, cast=bool)
AUTH_COOKIE_ACCESS = "ecareer_access"
AUTH_COOKIE_REFRESH = "ecareer_refresh"
AUTH_COOKIE_SECURE = config("AUTH_COOKIE_SECURE", default=True, cast=bool)
AUTH_COOKIE_SAMESITE = "Lax"
AUTH_COOKIE_DOMAIN = config("AUTH_COOKIE_DOMAIN", default="") or None
# The refresh cookie is only sent to the auth endpoints.
# Must cover /api/v1/auth/ (refresh, logout) and /api/v1/users/me/change-password/ (keeps the caller's session).
AUTH_COOKIE_REFRESH_PATH = "/api/v1/"
if AUTH_COOKIE_MODE:
    # Lets the Origin check pass for the web app's origin (API on another host or port).
    CSRF_TRUSTED_ORIGINS = [o for o in config("CORS_ALLOWED_ORIGINS", default="", cast=Csv()) if o.startswith("http")]

# ── django-allauth ────────────────────────────────────────────────────────────
ACCOUNT_ADAPTER = "apps.accounts.adapters.AccountAdapter"
ACCOUNT_EMAIL_REQUIRED = True
ACCOUNT_USERNAME_REQUIRED = False
ACCOUNT_AUTHENTICATION_METHOD = "email"
ACCOUNT_EMAIL_VERIFICATION = "mandatory"
ACCOUNT_CONFIRM_EMAIL_ON_GET = True
ACCOUNT_LOGIN_ON_EMAIL_CONFIRMATION = True
ACCOUNT_UNIQUE_EMAIL = True
# The user model has no username, so allauth's default display text is None and str(SocialAccount) raised in the admin.
ACCOUNT_USER_DISPLAY = lambda user: user.email  # noqa: E731

SOCIALACCOUNT_PROVIDERS = {
    "google": {
        "APP": {
            "client_id": config("GOOGLE_CLIENT_ID", default=""),
            "secret": config("GOOGLE_CLIENT_SECRET", default=""),
            "key": "",
        },
        "SCOPE": ["profile", "email"],
        "AUTH_PARAMS": {"access_type": "online"},
    }
}

# ── Spectacular (API Docs) ───────────────────────────────────────────────────
SPECTACULAR_SETTINGS = {
    "TITLE": "USAM Career Compass API",
    "DESCRIPTION": "REST API for the USAM Career Compass job platform. Serves job listings, user profiles, saved jobs, alerts, and admin functionality.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "TAGS": [
        {"name": "Auth", "description": "Authentication endpoints"},
        {"name": "Users", "description": "User profile management"},
        {"name": "Jobs", "description": "Job listings"},
        {"name": "Companies", "description": "Company profiles"},
        {"name": "Sources", "description": "Job sources"},
        {"name": "Tags", "description": "Job tags"},
        {"name": "Saved Jobs", "description": "User saved jobs"},
        {"name": "Alerts", "description": "Job alert subscriptions"},
        {"name": "Notifications", "description": "In-app notifications"},
        {"name": "Analytics", "description": "Admin analytics"},
        {"name": "Feature Flags", "description": "Feature toggle management"},
        {"name": "System", "description": "Health check and utilities"},
    ],
}

# ── CORS ─────────────────────────────────────────────────────────────────────
CORS_ALLOWED_ORIGINS = config(
    "CORS_ALLOWED_ORIGINS",
    default="http://localhost:5173,http://localhost:3000",
    cast=Csv(),
)
CORS_ALLOW_CREDENTIALS = True

# ── External API tokens (optional) ───────────────────────────────────────────
GITHUB_TOKEN = config("GITHUB_TOKEN", default="")

# ── Frontend ─────────────────────────────────────────────────────────────────
FRONTEND_URL = config("FRONTEND_URL", default="http://localhost:5173")
# The built SPA index.html. Django serves it with the job or company head put in (apps/core/seo_head.py).
FRONTEND_DIST_INDEX = config("FRONTEND_DIST_INDEX", default="/var/www/usam/frontend/dist/index.html")
# Email Center: the one SNS topic whose SES notifications /emails/ses-webhook/ accepts. Required: while empty the
# webhook refuses every request (apps/emails/ses_webhook.py).
SES_SNS_TOPIC_ARN = config("SES_SNS_TOPIC_ARN", default="")
# ── Synthetic monitoring (spec 09 req 1.1). Own site only; off by default ────
MONITORING_SYNTHETIC_ENABLED = config("MONITORING_SYNTHETIC_ENABLED", default=False, cast=bool)
# None = defaults built from FRONTEND_URL. Or a list of
# {"name": ..., "path": "/health/", "expected_status": 200}.
MONITORING_SYNTHETIC_CHECKS = None
MONITORING_SYNTHETIC_TIMEOUT = config("MONITORING_SYNTHETIC_TIMEOUT", default=10, cast=int)
MONITORING_DIRECT_LINK_SAMPLE_SIZE = config("MONITORING_DIRECT_LINK_SAMPLE_SIZE", default=20, cast=int)
MONITORING_DIRECT_LINK_MIN_ALIVE = config("MONITORING_DIRECT_LINK_MIN_ALIVE", default=0.9, cast=float)
MONITORING_DIRECT_LINK_HOST_DELAY = config("MONITORING_DIRECT_LINK_HOST_DELAY", default=1.0, cast=float)
# ── Security summary (spec 09 task 5). One digest, off by default ────────────
MONITORING_SECURITY_SUMMARY_ENABLED = config("MONITORING_SECURITY_SUMMARY_ENABLED", default=False, cast=bool)
# Window per run, in hours. The beat runs every 6 hours: keep both equal.
MONITORING_SECURITY_SUMMARY_HOURS = config("MONITORING_SECURITY_SUMMARY_HOURS", default=6, cast=int)
# System health extras (spec 09 req 1.2). Unset backup marker = "not configured" (not red).
# Empty TLS host list = the FRONTEND_URL host (https only). Comma separated, own hosts only.
MONITORING_BACKUP_MARKER_PATH = config("MONITORING_BACKUP_MARKER_PATH", default="")
MONITORING_BACKUP_MAX_AGE_HOURS = config("MONITORING_BACKUP_MAX_AGE_HOURS", default=30, cast=int)
MONITORING_TLS_HOSTS = [h.strip() for h in config("MONITORING_TLS_HOSTS", default="").split(",") if h.strip()]
MONITORING_SECURITY_FAILED_LOGIN_PER_IP = config("MONITORING_SECURITY_FAILED_LOGIN_PER_IP", default=5, cast=int)
MONITORING_SECURITY_DENIED_PER_ACTOR = config("MONITORING_SECURITY_DENIED_PER_ACTOR", default=20, cast=int)
MONITORING_SECURITY_EXPORTS_PER_ACTOR = config("MONITORING_SECURITY_EXPORTS_PER_ACTOR", default=5, cast=int)
# Host used in tracked email links (open pixel, click redirect). Empty = FRONTEND_URL.
EMAIL_TRACKING_DOMAIN = config("EMAIL_TRACKING_DOMAIN", default="")

# Win-back (spec 08 task 5). The owner set no limits, so these are defaults. Change them with env values.
# At most WINBACK_MAX_MESSAGES_PER_USER win-back messages to one user in any WINBACK_CAP_DAYS days.
WINBACK_MAX_MESSAGES_PER_USER = config("WINBACK_MAX_MESSAGES_PER_USER", default=1, cast=int)
WINBACK_CAP_DAYS = config("WINBACK_CAP_DAYS", default=30, cast=int)
# Share of each audience that is never messaged and is used as the comparison group (0 to 0.5).
WINBACK_HOLDOUT_SHARE = config("WINBACK_HOLDOUT_SHARE", default=0.10, cast=float)
# Days after approval in which a return counts as a result of the campaign.
WINBACK_MEASURE_DAYS = config("WINBACK_MEASURE_DAYS", default=14, cast=int)

# ── Payments: Mastercard Gateway (MPGS) Hosted Checkout, ALEXBANK ────────────
# This site's own merchant id only. Nothing is shared with other USAM sites.
# Everything stays off until PAYMENTS_ENABLED=true. Values come from env only.
PAYMENTS_ENABLED = config("PAYMENTS_ENABLED", default=False, cast=bool)
# Staff test mode: comma-separated emails. When set, ONLY these users can start a checkout (all others get the
# same 503 as "payments off"). Empty = no restriction. Use with the MPGS TEST base URL; see deploy/test-payment-steps.md.
PAYMENTS_TEST_USERS = [e.strip().lower() for e in config("PAYMENTS_TEST_USERS", default="").split(",") if e.strip()]
PAYMENTS_PLATFORM_PREFIX = config("PAYMENTS_PLATFORM_PREFIX", default="C")
MPGS_MERCHANT_ID = config("MPGS_MERCHANT_ID", default="")
MPGS_API_PASSWORD = config("MPGS_API_PASSWORD", default="")
MPGS_WEBHOOK_SECRET = config("MPGS_WEBHOOK_SECRET", default="")  # used in P2
MPGS_BASE_URL = config("MPGS_BASE_URL", default="")  # test or live host
MPGS_API_VERSION = config("MPGS_API_VERSION", default="100")
# Sale operation name. Docs list AUTHORIZE, PAY, VERIFY. Never hard-code PURCHASE.
MPGS_SALE_OPERATION = config("MPGS_SALE_OPERATION", default="PAY")
MPGS_RETURN_URL = config("MPGS_RETURN_URL", default="https://jobs.usamif.com/payment/result")
MPGS_MERCHANT_NAME = config("MPGS_MERCHANT_NAME", default="")
MPGS_ORDER_ID_MAX_LEN = config("MPGS_ORDER_ID_MAX_LEN", default=40, cast=int)
MPGS_TIMEOUT_SECONDS = config("MPGS_TIMEOUT_SECONDS", default=15, cast=int)
MPGS_SESSION_THROTTLE_RATE = config("MPGS_SESSION_THROTTLE_RATE", default="10/min")  # per user, session endpoint
# Webhook header names, used in P2. Unconfirmed, see the plan.
MPGS_WEBHOOK_SECRET_HEADER = config("MPGS_WEBHOOK_SECRET_HEADER", default="X-Notification-Secret")
MPGS_WEBHOOK_ID_HEADER = config("MPGS_WEBHOOK_ID_HEADER", default="X-Notification-Id")

# ── User code execution (owner decision OD-01) ──────────────────────────────
# Off until an isolated runner exists. Covers interview coding practice and
# assessment coding questions (apps/core/code_execution.py).
# Recommendations: boost scores by saved/applied/viewed/dismissed jobs (max +/-10%).
RECO_BEHAVIOUR_SIGNALS_ENABLED = config("RECO_BEHAVIOUR_SIGNALS_ENABLED", default=False, cast=bool)
CODE_EXECUTION_ENABLED = config("CODE_EXECUTION_ENABLED", default=False, cast=bool)

# SEC-21: deployed commit for /health/ when the server has no .git folder (optional).
GIT_SHA = config("GIT_SHA", default="")

# ── Internationalization ─────────────────────────────────────────────────────
LANGUAGE_CODE = "en-us"
# Admin languages (apps/core/admin_locale.py applies the choice on /admin/ pages only).
LANGUAGES = [("en", "English"), ("ar", "العربية")]
LOCALE_PATHS = [BASE_DIR / "locale"]  # noqa: F405
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

# ── Currency (directive: EGP is the platform default; NEVER silently convert) ─
# Three independent currency concepts exist on this platform and must never be
# conflated:
#   PLATFORM_BASE_CURRENCY   — the platform's own default/display currency.
#                              Egyptian Pound (EGP) per the Legal/Privacy/
#                              Payments directive. Used wherever a currency
#                              isn't otherwise specified by the object itself
#                              (e.g. a new Package/Order/wallet with no
#                              explicit currency).
#   JOB_SALARY_CURRENCY       — NOT a single global value. Each job posting
#                              carries its OWN `salary_currency` field
#                              (apps.jobs.models.Job.salary_currency,
#                              apps.employers.models.<JobPosting>.salary_currency)
#                              reflecting what the employer actually offers.
#                              This setting is intentionally NOT defined here —
#                              do not add one that would imply a single global
#                              salary currency. See audit/
#                              LEGAL_PRIVACY_COMPLIANCE_MASTER.md for the
#                              known Job model USD-default vs employer
#                              job-posting model EGP-default inconsistency,
#                              flagged for a business/legal decision rather
#                              than silently changed by this directive.
#   PAYMENT_TRANSACTION_CURRENCY — set per Order/Payment/Invoice/Refund row
#                              (apps.payments.models.Currency), defaulting to
#                              PLATFORM_BASE_CURRENCY but always stored
#                              explicitly per transaction — never implied.
PLATFORM_BASE_CURRENCY = config("PLATFORM_BASE_CURRENCY", default="EGP")

# ── Email defaults (override per environment) ────────────────────────────────
DEFAULT_FROM_EMAIL = config("DEFAULT_FROM_EMAIL", default="noreply@usam.jobs")
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

# ── Static & Media Files ─────────────────────────────────────────────────────
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_STORAGE = "whitenoise.storage.CompressedManifestStaticFilesStorage"

MEDIA_URL = "/media/"
MEDIA_ROOT = config("MEDIA_ROOT", default=str(BASE_DIR / "media"))
MAX_UPLOAD_SIZE = config("MAX_UPLOAD_SIZE_MB", default=10, cast=int) * 1024 * 1024

# Private uploads (CVs, application CV snapshots, company-claim documents, student evidence) live here, outside
# MEDIA_ROOT, and nginx never serves this folder. apps/core/storage.py routes by folder prefix.
PRIVATE_MEDIA_ROOT = config("PRIVATE_MEDIA_ROOT", default=str(BASE_DIR / "private_media"))
DEFAULT_FILE_STORAGE = "apps.core.storage.PrivateRoutingStorage"

# Retention and interview audio limits (the defaults match the code that reads them).
CONTACT_RETENTION_DAYS = config("CONTACT_RETENTION_DAYS", default=365, cast=int)
INTERVIEW_AUDIO_MAX_BYTES = config("INTERVIEW_AUDIO_MAX_BYTES", default=10 * 1024 * 1024, cast=int)
INTERVIEW_AUDIO_MAX_SECONDS = config("INTERVIEW_AUDIO_MAX_SECONDS", default=300, cast=int)
INTERVIEW_AUDIO_DELETE_AFTER_TRANSCRIPTION = config("INTERVIEW_AUDIO_DELETE_AFTER_TRANSCRIPTION", default=True, cast=bool)

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ── Admin URL ────────────────────────────────────────────────────────────────
ADMIN_URL = config("ADMIN_URL", default="admin/")

# Controlled exports (spec 01 task 8). Files are kept OUTSIDE MEDIA_ROOT: nginx serves /media/ to everybody.
EXPORT_ROOT = config("EXPORT_ROOT", default=str(BASE_DIR / "private_exports"))
EXPORT_MAX_PENDING = config("EXPORT_MAX_PENDING", default=3, cast=int)

# Spec 01 task 2: staff must sign in with TOTP. Off in dev and tests unless set.
# Production turns it on in production.py (break-glass: ADMIN_MFA_REQUIRED=false in the env).
ADMIN_MFA_REQUIRED = config("ADMIN_MFA_REQUIRED", default=False, cast=bool)
ADMIN_STEPUP_MINUTES = config("ADMIN_STEPUP_MINUTES", default=10, cast=int)
# Optional: comma-separated addresses or networks allowed to open /admin/ (empty = no IP limit).
ADMIN_IP_ALLOWLIST = config("ADMIN_IP_ALLOWLIST", default="")
# Bulk actions above these row counts ask for step-up (password or two-step code).
ADMIN_BULK_STEPUP_ROWS = config("ADMIN_BULK_STEPUP_ROWS", default=25, cast=int)
ADMIN_BULK_DELETE_STEPUP_ROWS = config("ADMIN_BULK_DELETE_STEPUP_ROWS", default=5, cast=int)
# One staff user past either limit in 24 h raises a high security alert (apps/core/exports.check_unusual_volume).
ADMIN_EXPORT_ALERT_ROWS = config("ADMIN_EXPORT_ALERT_ROWS", default=20000, cast=int)
ADMIN_EXPORT_ALERT_COUNT = config("ADMIN_EXPORT_ALERT_COUNT", default=10, cast=int)
# P01 (AUDIT 12.1 for staff): a staff sign-in ends after this long without an admin call, and at most this long
# after it began, whatever the activity. 0 turns that limit off. Enforced in apps/accounts/admin_session.py.
ADMIN_IDLE_TIMEOUT_MINUTES = config("ADMIN_IDLE_TIMEOUT_MINUTES", default=30, cast=int)
ADMIN_ABSOLUTE_TIMEOUT_HOURS = config("ADMIN_ABSOLUTE_TIMEOUT_HOURS", default=12, cast=float)
MFA_ISSUER = config("MFA_ISSUER", default="E-Career")
# Key for the recovery-code hashes. Set it once, before staff enrol, and never change it. Empty: SECRET_KEY is used.
MFA_PEPPER = config("MFA_PEPPER", default="")

# ── Unfold Admin Theme ───────────────────────────────────────────────────────
# Brand: teal #0A3836 (site --primary), bright emerald #2DBE92 (dark-mode brand), warm paper #F8F6F1.
# Fonts: Inter (Latin) and Cairo (Arabic), the same files as the web app (apps/core/static/admin_brand/).
from django.templatetags.static import static as _static  # noqa: E402
from django.utils.translation import gettext_lazy as _  # noqa: E402

UNFOLD = {
    "SITE_TITLE": _("USAM Jobs Admin"),
    "SITE_HEADER": _("USAM Jobs"),
    "SITE_SUBHEADER": _("Admin"),
    "SITE_URL": "/",
    "SITE_ICON": {
        "light": lambda request: _static("admin_brand/usam-mark.svg"),
        "dark": lambda request: _static("admin_brand/usam-mark.svg"),
    },
    "SITE_FAVICONS": [
        {"rel": "icon", "sizes": "any", "type": "image/svg+xml",
         "href": lambda request: _static("admin_brand/usam-mark.svg")},
    ],
    "SHOW_LANGUAGES": True,
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": True,
    "STYLES": [lambda request: _static("admin_brand/admin.css")],
    "SCRIPTS": [],
    "COLORS": {
        "base": {
            "50": "hsl(40 30% 97%)",
            "100": "hsl(40 20% 94%)",
            "200": "hsl(160 10% 88%)",
            "300": "hsl(165 8% 78%)",
            "400": "hsl(168 6% 60%)",
            "500": "hsl(170 6% 45%)",
            "600": "hsl(172 8% 35%)",
            "700": "hsl(172 12% 26%)",
            "800": "hsl(172 20% 16%)",
            "900": "hsl(174 30% 9%)",
            "950": "hsl(174 38% 6%)",
        },
        "primary": {
            "50": "hsl(170 45% 96%)",
            "100": "hsl(170 42% 90%)",
            "200": "hsl(168 40% 80%)",
            "300": "hsl(165 45% 65%)",
            "400": "hsl(162 55% 52%)",
            "500": "hsl(162 62% 46%)",
            "600": "hsl(178 66% 19%)",
            "700": "hsl(178 72% 13%)",
            "800": "hsl(178 78% 10%)",
            "900": "hsl(178 80% 8%)",
            "950": "hsl(178 85% 5%)",
        },
    },
    "SIDEBAR": {
        "show_search": True,
        "command_search": True,
        "show_all_applications": False,
        "navigation": "apps.core.admin_upgrade.sidebar_navigation",
    },
    "COMMAND": {"search_models": True, "show_history": False},
    "TABS": [],
    "ENVIRONMENT": "config.admin_dashboard.environment_callback",
    "DASHBOARD_CALLBACK": "config.admin_dashboard.dashboard_callback",
}

# ── Encryption ──────────────────────────────────────────────────────────────
FIELD_ENCRYPTION_KEY = config('FIELD_ENCRYPTION_KEY', default='')

if not FIELD_ENCRYPTION_KEY:
    import warnings
    warnings.warn(
        "FIELD_ENCRYPTION_KEY not set! Encrypted fields will not work. "
        "Generate one with: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
    )

# ── Celery Configuration ──────────────────────────────────────────────────────
CELERY_BROKER_URL = config('CELERY_BROKER_URL', default='redis://localhost:6379/0')
CELERY_RESULT_BACKEND = config('CELERY_RESULT_BACKEND', default='redis://localhost:6379/0')
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = 'UTC'
CELERY_BEAT_SCHEDULER = 'django_celery_beat.schedulers:DatabaseScheduler'

# ── ClamAV Malware Scanning ───────────────────────────────────────────────────
CLAMAV_HOST = config('CLAMAV_HOST', default=None)
CLAMAV_PORT = config('CLAMAV_PORT', default=3310, cast=int)
CLAMAV_SOCKET = config('CLAMAV_SOCKET', default='/var/run/clamav/clamd.ctl')
CLAMAV_FAIL_CLOSED = config('CLAMAV_FAIL_CLOSED', default=True, cast=bool)

# ── AWS Bedrock Configuration ─────────────────────────────────────────────────
AWS_ACCESS_KEY_ID = config('AWS_ACCESS_KEY_ID', default='')
AWS_SECRET_ACCESS_KEY = config('AWS_SECRET_ACCESS_KEY', default='')
AWS_DEFAULT_REGION = config('AWS_DEFAULT_REGION', default='us-east-1')
BEDROCK_MODEL_ID = config('BEDROCK_MODEL_ID', default='us.anthropic.claude-3-5-haiku-20241022-v1:0')

# ── Intelligence Layer Configuration ─────────────────────────────────────────
AI_USER_DAILY_TOKEN_LIMIT = config('AI_USER_DAILY_TOKEN_LIMIT', default=50000, cast=int)
AI_MODEL_OVERRIDES = {}  # Override model routing per task type

# Change Detection (career page monitoring)
CHANGE_DETECTION_URL = config('CHANGE_DETECTION_URL', default='http://localhost:5000')
CHANGE_DETECTION_API_KEY = config('CHANGE_DETECTION_API_KEY', default='')

# ── Scrapling adaptive-extraction runner (Tier 3, §15/§16) ───────────────────
# Two ways to point the Tier-3 adaptive fallback at the ISOLATED Scrapling
# runtime (NEVER the main backend venv - lxml>=6.1.1 required by Scrapling
# conflicts with docling's lxml<6.0.0 pin, a confirmed real conflict):
#
#   1. SCRAPLING_RUNNER_CMD - the full command list to invoke per-extraction,
#      e.g. for the reproducible Docker image built from
#      apps/scraper/extraction_runners/Dockerfile:
#        SCRAPLING_RUNNER_CMD=docker,run,--rm,-i,usam-scrapling-runner:0.4.15
#      Takes priority over SCRAPLING_RUNNER_PYTHON when set.
#   2. SCRAPLING_RUNNER_PYTHON - path to a python executable inside a plain
#      isolated venv (non-Docker setup); the runner script path is appended
#      automatically by _adaptive_fallback_runner (apps/scraper/tasks.py).
#
# Both are empty by default: the Tier-3 adaptive fallback is inert (returns
# []) until one is explicitly configured for a given environment. See
# apps/scraper/extraction_runners/scrapling_runner.py and
# apps/scraper/extraction_runners/Dockerfile for build/run instructions.
SCRAPLING_RUNNER_CMD = config('SCRAPLING_RUNNER_CMD', default='', cast=Csv())
SCRAPLING_RUNNER_PYTHON = config('SCRAPLING_RUNNER_PYTHON', default='')

# Optional tier-4 (AI extraction, ScrapeGraphAI) and tier-5 (agentic, Browser Use) runners
# (apps/scraper/ai_runners.py, docs/decisions/0005-ai-scraping-runners.md). Empty command = feature off.
# Each is the full command list, e.g. docker,run,--rm,-i,--network,none,usam-ai-extraction-runner:1
# (tier 5 needs network: omit --network none). They are also behind the switches
# scraper_tier4_ai and scraper_tier5_agentic, which default OFF.
SCRAPER_TIER4_RUNNER_CMD = config('SCRAPER_TIER4_RUNNER_CMD', default='', cast=Csv())
SCRAPER_TIER5_RUNNER_CMD = config('SCRAPER_TIER5_RUNNER_CMD', default='', cast=Csv())
SCRAPER_TIER4_DAILY_QUOTA = config('SCRAPER_TIER4_DAILY_QUOTA', default=200, cast=int)
SCRAPER_TIER5_DAILY_QUOTA = config('SCRAPER_TIER5_DAILY_QUOTA', default=20, cast=int)

# O19-8.1 S2 politeness (apps/scraper/politeness.py): identified bot and a
# minimum gap in seconds between two calls to the same host.
SCRAPER_USER_AGENT = config('SCRAPER_USER_AGENT', default='E-Career-JobBot/1.0 (+https://jobs.usamif.com)')
SCRAPER_NEAR_DUP_ENABLED = config('SCRAPER_NEAR_DUP_ENABLED', default=False, cast=bool)
SCRAPER_MIN_INTERVAL_SECONDS = config('SCRAPER_MIN_INTERVAL_SECONDS', default=1.0, cast=float)
# When True, a Source can only be (re)activated with a compliance_note and a passing
# robots.txt check (error code source_not_compliant). Default False keeps current
# behaviour; already-active sources are never deactivated by the gate.
SCRAPER_REQUIRE_COMPLIANCE = config('SCRAPER_REQUIRE_COMPLIANCE', default=False, cast=bool)
# Folder for the per-host slot lock files shared by all workers on this machine.
# Empty means a folder in the system temp dir.
SCRAPER_SLOT_DIR = config('SCRAPER_SLOT_DIR', default='')
# Spec 02: resolve aggregator-discovered jobs to the employer's own apply URL.
SCRAPER_EMPLOYER_RESOLVER_ENABLED = config('SCRAPER_EMPLOYER_RESOLVER_ENABLED', default=False, cast=bool)

# ── AWS Billing Alerts Configuration ───────────────────────────────────────────
# CloudWatch billing alarm thresholds (in USD)
# Seller details printed on invoices and receipts. Empty means "not set" (shown as such, never invented).
BILLING_SELLER_NAME = config('BILLING_SELLER_NAME', default='')
BILLING_SELLER_TAX_ID = config('BILLING_SELLER_TAX_ID', default='')
BILLING_SELLER_ADDRESS = config('BILLING_SELLER_ADDRESS', default='')

AWS_BILLING_ALERT_THRESHOLD = config('AWS_BILLING_ALERT_THRESHOLD', default=100, cast=float)
AWS_BILLING_ALERT_EMAIL = config('AWS_BILLING_ALERT_EMAIL', default='')
AWS_BILLING_MONITOR_ENABLED = config('AWS_BILLING_MONITOR_ENABLED', default=False, cast=bool)

# ── Django Channels Configuration ─────────────────────────────────────────────
ASGI_APPLICATION = 'config.asgi.application'

CHANNEL_LAYERS = {
    'default': {
        'BACKEND': 'channels_redis.core.RedisChannelLayer',
        'CONFIG': {
            "hosts": [config('REDIS_HOST', default='redis://localhost:6379/0')],
        },
    },
}

# ── Typesense Configuration ──────────────────────────────────────────────────
TYPESENSE_HOST = config('TYPESENSE_HOST', default='localhost')
TYPESENSE_PORT = config('TYPESENSE_PORT', default='8108')
TYPESENSE_PROTOCOL = config('TYPESENSE_PROTOCOL', default='http')
TYPESENSE_API_KEY = config('TYPESENSE_API_KEY', default='ecareer_typesense_dev_key')
SEARCH_TRUST_SCORE_THRESHOLD = config('SEARCH_TRUST_SCORE_THRESHOLD', default=0.4, cast=float)
# Spec 02 task 3: GET-only check that the direct apply page still shows the vacancy.
VERIFICATION_POSTING_PRESENCE_ENABLED = config('VERIFICATION_POSTING_PRESENCE_ENABLED', default=False, cast=bool)
# Spec 02 task 5: scheduled re-check of visible jobs' apply links (two-strike demotion).
VERIFICATION_REVERIFY_ENABLED = config('VERIFICATION_REVERIFY_ENABLED', default=False, cast=bool)
VERIFICATION_REVERIFY_STALE_HOURS = config('VERIFICATION_REVERIFY_STALE_HOURS', default=24, cast=int)
VERIFICATION_REVERIFY_BATCH_SIZE = config('VERIFICATION_REVERIFY_BATCH_SIZE', default=200, cast=int)


# ── Rashid AI Configuration ───────────────────────────────────────────────────
RASHID_CONFIG = {
    'dialect': 'egyptian_arabic',
    'personality': 'supportive_mentor',
    'max_conversation_history': 50,
    'course_platform_url': 'https://edu.usamif.com',
    'privacy_mode': True,  # Admin cannot read conversation content
}

# ── Structlog Configuration ──────────────────────────────────────────────────
import structlog

structlog.configure(
    processors=[
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.filter_by_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
    ],
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    cache_logger_on_first_use=True,
)

# ── GZIP Compression (70-90% smaller payloads) ───────────────────────────────
MIDDLEWARE = [
    'django.middleware.gzip.GZipMiddleware',  # Add first for compression
] + MIDDLEWARE

# ── Caching Configuration (API Response Caching) ───────────────────────────────
CACHES = {
    'default': {
        'BACKEND': 'django_redis.cache.RedisCache',
        'LOCATION': config('REDIS_CACHE_URL', default='redis://localhost:6379/1'),
        'TIMEOUT': 300,  # 5 minutes default
        'OPTIONS': {
            'CLIENT_CLASS': 'django_redis.client.DefaultClient',
            # A Redis outage must not turn normal pages into 500s: reads miss, writes are skipped.
            # Auth throttles fail closed on their own (apps/core/throttles.py).
            'IGNORE_EXCEPTIONS': True,
        }
    }
}

# ── Logging ──────────────────────────────────────────────────────────────────
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "[{asctime}] {levelname} [{request_id}] {name} {message}",
            "style": "{",
        },
        "json": {
            "()": structlog.stdlib.ProcessorFormatter,
            "processor": structlog.processors.JSONRenderer(),
            "foreign_pre_chain": [
                structlog.contextvars.merge_contextvars,
                structlog.stdlib.add_logger_name,
                structlog.stdlib.add_log_level,
                structlog.processors.TimeStamper(fmt="iso"),
            ],
        },
        "simple": {
            "format": "{levelname} {message}",
            "style": "{",
        },
    },
    "filters": {
        "request_id": {"()": "apps.core.request_id.RequestIdFilter"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "verbose",
            "filters": ["request_id"],
        },
        "json_console": {
            "class": "logging.StreamHandler",
            "formatter": "json",
            "filters": ["request_id"],
        },
        "file": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": str(BASE_DIR / "logs" / "django.log"),
            "maxBytes": 1024 * 1024 * 5,  # 5 MB
            "backupCount": 3,
            "formatter": "verbose",
            "filters": ["request_id"],
        },
    },
    "root": {
        "handlers": ["console"],
        "level": "INFO",
    },
    "loggers": {
        "django": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "apps": {
            "handlers": ["console"],
            "level": "DEBUG",
            "propagate": False,
        },
    },
}

# ── Sentry Error Tracking ─────────────────────────────────────────────────────
# Started in apps.core.apps.CoreConfig.ready via apps.core.error_tracking (scrubbed, release from the git sha).
SENTRY_DSN = config("SENTRY_DSN", default="")

# Spec 13: EGP per 1 USD, used only to estimate AI margin for plans priced in EGP (0 = unknown)
AI_COST_EGP_PER_USD = config("AI_COST_EGP_PER_USD", default=0, cast=float)

# The plan changes form in the admin has about 900 fields (every limit of every plan); Django's default stops at 1000.
DATA_UPLOAD_MAX_NUMBER_FIELDS = 3000

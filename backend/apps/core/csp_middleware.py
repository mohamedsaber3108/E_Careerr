"""
Content-Security-Policy middleware (directive item 18, matrix row SEC-14).

Mode switch: setting CSP_ENFORCE (env, default False).
  - False: the policy is sent as `Content-Security-Policy-Report-Only` (nothing is blocked).
  - True : the same policy is sent as the enforcing `Content-Security-Policy` header, and the Report-Only
           header is dropped (it would only repeat the same reports).
Both carry `report-uri` to /api/v1/monitoring/csp-report/ (apps/monitoring/csp_reports.py), so the owner can
read `manage.py csp_report_summary` before flipping the switch.

Scope: this header is set on responses Django produces (API, Django admin, static through WhiteNoise). The SPA's
index.html is served by nginx, so its policy needs the same string in nginx (owner/deploy step, see docs).

The policy depends on the path (one profile each):
  - default (API, everything else): scripts only from 'self' plus the card gateway origin (MPGS_BASE_URL, the
    Hosted Checkout script is <MPGS_BASE_URL>/static/checkout/checkout.min.js, loaded by the SPA).
  - /admin/ (Unfold): scripts 'self' + a per-response nonce + 'unsafe-eval'. Unfold's Alpine.js build evaluates
    x-data expressions, which needs 'unsafe-eval'; Unfold, theme.js, shell.js and webauthn.js are all external
    files, so 'unsafe-inline' is NOT allowed for scripts. Our own templates can add inline scripts with the nonce
    (context processor `csp_nonce`, also `request.csp_nonce`).
  - /api/docs/ and /api/redoc/ (staff only): drf-spectacular loads Swagger UI / Redoc from cdn.jsdelivr.net and
    uses inline script, so that profile allows both.
Styles keep 'unsafe-inline' everywhere: React and Unfold use style attributes, which a nonce cannot cover.

Origin inventory (verified against code):
  - 'self'                       SPA, API (nginx /api/ proxy), /media/ (local disk, no S3 origin in the browser)
  - wss:/ws: same origin         Django Channels (Rashid chat derives wss://<host> from window.location)
  - fonts.googleapis.com / fonts.gstatic.com   frontend/src/index.css @import
  - checkout.stripe.com          Stripe hosted checkout (full-page navigation; frame/form-action only)
  - accounts.google.com          Google OAuth redirect (django-allauth)
  - MPGS_BASE_URL origin         Mastercard Gateway Hosted Checkout script, payment page, form posts
No analytics/tracking SDKs exist.
"""
from __future__ import annotations

import secrets
from urllib.parse import urlparse

from django.conf import settings

REPORT_URI_PATH = "/api/v1/monitoring/csp-report/"
DOCS_PREFIXES = ("/api/docs/", "/api/redoc/")
ADMIN_PREFIX = "/admin/"


def gateway_origin() -> str:
    """https origin of the MPGS gateway from settings, or '' when unset or not https."""
    base = str(getattr(settings, "MPGS_BASE_URL", "") or "").strip()
    parsed = urlparse(base)
    if parsed.scheme != "https" or not parsed.netloc:
        return ""
    return f"https://{parsed.netloc}"


def build_policy(path: str, nonce: str = "") -> str:
    gw = gateway_origin()
    gw_list = [gw] if gw else []
    if path.startswith(DOCS_PREFIXES):
        script = ["'self'", "'unsafe-inline'", "https://cdn.jsdelivr.net"]
        extra = ["worker-src 'self' blob:"]
    elif path.startswith(ADMIN_PREFIX):
        script = ["'self'", "'unsafe-eval'"] + ([f"'nonce-{nonce}'"] if nonce else [])
        extra = []
    else:
        script = ["'self'"] + gw_list
        extra = []
    parts = [
        "default-src 'self'",
        "script-src " + " ".join(script),
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com"
        + (" https://cdn.jsdelivr.net" if path.startswith(DOCS_PREFIXES) else ""),
        "font-src 'self' data: https://fonts.gstatic.com",
        "img-src 'self' data: blob:" + (" https:" if path.startswith(DOCS_PREFIXES) else ""),
        "connect-src 'self' wss: ws:",
        " ".join(["frame-src", "https://checkout.stripe.com", "https://accounts.google.com", *gw_list]),
        " ".join(["form-action", "'self'", "https://checkout.stripe.com", "https://accounts.google.com", *gw_list]),
        "object-src 'none'",
        "base-uri 'self'",
        "frame-ancestors 'none'",
        *extra,
        f"report-uri {REPORT_URI_PATH}",
    ]
    return "; ".join(parts)


class ContentSecurityPolicyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        nonce = secrets.token_urlsafe(16)
        request.csp_nonce = nonce
        response = self.get_response(request)
        policy = build_policy(request.path, nonce)
        if getattr(settings, "CSP_ENFORCE", False):
            response["Content-Security-Policy"] = policy
            if "Content-Security-Policy-Report-Only" in response:
                del response["Content-Security-Policy-Report-Only"]
        else:
            response["Content-Security-Policy-Report-Only"] = policy
        return response


# Old name, still referenced by older settings files.
ContentSecurityPolicyReportOnlyMiddleware = ContentSecurityPolicyMiddleware


def csp_nonce(request):
    """Template context processor: {{ csp_nonce }} for inline <script nonce="..."> blocks."""
    return {"csp_nonce": getattr(request, "csp_nonce", "")}

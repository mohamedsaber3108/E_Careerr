"""JWT in httpOnly cookies, behind AUTH_COOKIE_MODE (spec 09 task 3).

Dual support: a request that carries an Authorization header is authenticated from the header, as
before. Only when there is no usable header, and the flag is on, the access cookie is used. Cookie
requests that change data (anything but GET/HEAD/OPTIONS) must pass Django's CSRF check.
"""
from __future__ import annotations

from django.conf import settings
from django.middleware.csrf import CsrfViewMiddleware, get_token
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken

SAFE_METHODS = ("GET", "HEAD", "OPTIONS", "TRACE")


def cookie_mode() -> bool:
    return bool(getattr(settings, "AUTH_COOKIE_MODE", False))


class _CSRFCheck(CsrfViewMiddleware):
    def _reject(self, request, reason):  # return the reason instead of an HTTP response
        return reason


def enforce_csrf(request) -> None:
    """Raise a 403 unless the request carries a valid CSRF cookie and X-CSRFToken header."""
    check = _CSRFCheck(lambda r: None)
    check.process_request(request)
    reason = check.process_view(request, None, (), {})
    if reason:
        raise PermissionDenied(f"CSRF Failed: {reason}")


class CookieJWTAuthentication(JWTAuthentication):
    """Header first (unchanged), then the access cookie when AUTH_COOKIE_MODE is on."""

    def authenticate(self, request):
        result = self._authenticate(request)
        if result is not None:
            from apps.accounts import admin_session

            admin_session.enforce(request, result[0], result[1])  # P01: staff idle and absolute limits
        return result

    def _authenticate(self, request):
        result = super().authenticate(request)
        if result is not None or not cookie_mode():
            return result
        raw = request.COOKIES.get(settings.AUTH_COOKIE_ACCESS)
        if not raw:
            return None
        try:
            validated = self.get_validated_token(raw)
            user = self.get_user(validated)
        except (InvalidToken, AuthenticationFailed):
            # An expired cookie is "not signed in", so the client can call the refresh endpoint.
            return None
        if request.method not in SAFE_METHODS:
            enforce_csrf(request)
        return user, validated


def _cookie_kwargs() -> dict:
    return {
        "httponly": True,
        "secure": bool(getattr(settings, "AUTH_COOKIE_SECURE", True)),
        "samesite": getattr(settings, "AUTH_COOKIE_SAMESITE", "Lax"),
        "domain": getattr(settings, "AUTH_COOKIE_DOMAIN", None),
    }


def set_auth_cookies(response, access: str, refresh: str) -> None:
    from rest_framework_simplejwt.settings import api_settings

    kw = _cookie_kwargs()
    response.set_cookie(
        settings.AUTH_COOKIE_ACCESS, access, max_age=int(api_settings.ACCESS_TOKEN_LIFETIME.total_seconds()),
        path="/", **kw,
    )
    response.set_cookie(
        settings.AUTH_COOKIE_REFRESH, refresh, max_age=int(api_settings.REFRESH_TOKEN_LIFETIME.total_seconds()),
        path=settings.AUTH_COOKIE_REFRESH_PATH, **kw,
    )


def clear_auth_cookies(response) -> None:
    domain = getattr(settings, "AUTH_COOKIE_DOMAIN", None)
    response.delete_cookie(settings.AUTH_COOKIE_ACCESS, path="/", domain=domain, samesite=settings.AUTH_COOKIE_SAMESITE)
    response.delete_cookie(
        settings.AUTH_COOKIE_REFRESH, path=settings.AUTH_COOKIE_REFRESH_PATH, domain=domain,
        samesite=settings.AUTH_COOKIE_SAMESITE,
    )


def csrf_token_for(request) -> str:
    """Masked CSRF token; also makes the CSRF middleware set the csrftoken cookie on this response."""
    return get_token(getattr(request, "_request", request))


def token_payload(request, tokens: dict) -> dict:
    """What to merge into the JSON `data` of a call that issues tokens.

    Flag off: the tokens themselves (unchanged). Flag on: only a `csrf` value for the X-CSRFToken
    header, because the tokens travel in httpOnly cookies (see attach_cookies).
    """
    if not cookie_mode():
        return dict(tokens)
    return {"csrf": csrf_token_for(request)}


def attach_cookies(response, tokens: dict):
    """Flag on: set the access and refresh cookies on the response. Flag off: no-op. Returns it."""
    if cookie_mode():
        set_auth_cookies(response, tokens["access"], tokens["refresh"])
    return response

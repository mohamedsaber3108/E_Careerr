"""WebSocket sign-in with the same JWT as the HTTP API (spec 09 task 3).

Runs inside channels' AuthMiddlewareStack. A session-authenticated user is left alone. Otherwise the
handshake's Authorization: Bearer header is used (API clients), then, with AUTH_COOKIE_MODE on, the
access cookie (browsers). Browsers cannot set headers on a WebSocket, so the cookie is their only way.
The origin check in front of this (AllowedHostsOriginValidator) is what stops cross-site socket use.
"""
from __future__ import annotations

from http.cookies import SimpleCookie

from channels.db import database_sync_to_async
from channels.middleware import BaseMiddleware
from django.conf import settings
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed, InvalidToken


@database_sync_to_async
def _user_for_token(raw: str):
    auth = JWTAuthentication()
    try:
        token = auth.get_validated_token(raw)
        return auth.get_user(token), int(token.get("exp") or 0)
    except (InvalidToken, AuthenticationFailed):
        return None


def _raw_token(scope) -> str | None:
    headers = {k.lower(): v for k, v in scope.get("headers", [])}
    value = headers.get(b"authorization", b"").decode("latin-1").split()
    if len(value) == 2 and value[0] in settings.SIMPLE_JWT.get("AUTH_HEADER_TYPES", ("Bearer",)):
        return value[1]
    if getattr(settings, "AUTH_COOKIE_MODE", False):
        jar = SimpleCookie()
        try:
            jar.load(headers.get(b"cookie", b"").decode("latin-1"))
        except Exception:
            return None
        morsel = jar.get(settings.AUTH_COOKIE_ACCESS)
        return morsel.value if morsel else None
    return None


class JWTCookieAuthMiddleware(BaseMiddleware):
    async def __call__(self, scope, receive, send):
        user = scope.get("user")
        if user is None or not user.is_authenticated:
            raw = _raw_token(scope)
            if raw:
                found = await _user_for_token(raw)
                if found is not None:
                    # token_exp lets the consumer cut a socket whose token has run out (AUDIT 12.7).
                    scope = dict(scope, user=found[0], token_exp=found[1])
        return await super().__call__(scope, receive, send)

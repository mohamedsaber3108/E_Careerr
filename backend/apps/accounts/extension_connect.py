"""One-click connect for the browser extension (replaces pasting a token).

1. The signed-in user presses "Connect browser extension". POST /auth/extension-connect/code/ returns a one-time
   code: 60 seconds, single use, bound to that user. It is kept in the cache (hashed key), never in the database.
2. The site passes the code to the extension (content script on the E-Career origin). The extension's service worker
   calls POST /auth/extension-connect/exchange/ {code}. The exchange claims the code (a single atomic delete) and
   answers with a normal scoped, revocable extension token. The token is shown only to the extension.
3. The user sees the token in the list (GET /auth/extension-tokens/) and can revoke it there (DELETE .../revoke/).

Each issue and each successful exchange is audited. A wrong, expired or reused code gets the same 400 answer.
"""
import hashlib
import secrets

from django.core.cache import cache
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from apps.accounts.extension_tokens import ExtensionToken
from apps.core.audit import record

CODE_TTL_SECONDS = 60
CONNECT_TOKEN_NAME = "Browser extension (one-click)"
CONNECT_SCOPES = ["profile_read", "jobs_read", "autofill_log"]
_PREFIX = "ext-connect:v1:"


def _key(code: str) -> str:
    return _PREFIX + hashlib.sha256(code.encode()).hexdigest()


def issue_code(user) -> str | None:
    """A new code, or None when the cache did not keep it (for example Redis is down and the cache ignores errors).
    A code that cannot be exchanged must never be handed out, so the write is read back."""
    code = "ecc_" + secrets.token_urlsafe(24)
    key = _key(code)
    try:
        cache.set(key, user.pk, CODE_TTL_SECONDS)
        stored = cache.get(key) == user.pk
    except Exception:
        stored = False
    return code if stored else None


def claim_code(code: str):
    """The user id the code was issued to, or None. Single use: whoever deletes the key first wins."""
    if not isinstance(code, str) or not code.startswith("ecc_") or len(code) > 80:
        return None
    key = _key(code)
    user_id = cache.get(key)
    if user_id is None or not cache.delete(key):
        return None
    return user_id


class ConnectCodeThrottle(UserRateThrottle):
    scope = "extension_connect_code"

    def get_rate(self):
        return "10/minute"


class ConnectExchangeThrottle(AnonRateThrottle):
    scope = "extension_connect_exchange"

    def get_rate(self):
        return "20/minute"


class ExtensionConnectCodeView(APIView):
    """POST /auth/extension-connect/code/: a signed-in user asks for a one-time code."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ConnectCodeThrottle]

    def post(self, request):
        code = issue_code(request.user)
        if code is None:
            return Response({"success": False, "data": None, "message": "Connecting is not available right now. Try again in a minute.",
                             "errors": {"code": "temporarily_unavailable"}}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        record(request=request, actor=request.user, action="accounts.extension_connect.code",
               target=f"user:{request.user.pk}", result="allowed", status_code=200,
               reason="one-time code issued for the browser extension")
        return Response({"success": True, "data": {"code": code, "expires_in": CODE_TTL_SECONDS},
                         "message": "", "errors": None})


class ExtensionConnectExchangeView(APIView):
    """POST /auth/extension-connect/exchange/ {code}: the extension swaps the code for its token."""

    permission_classes = [AllowAny]
    authentication_classes = []  # the code is the credential
    throttle_classes = [ConnectExchangeThrottle]

    def post(self, request):
        user_id = claim_code(request.data.get("code"))
        user = None
        if user_id is not None:
            from django.contrib.auth import get_user_model

            user = get_user_model().objects.filter(pk=user_id, is_active=True).first()
        if user is None:
            return Response({"success": False, "data": None, "message": "This code is not valid. Connect again.",
                             "errors": {"code": "invalid_code"}}, status=status.HTTP_400_BAD_REQUEST)
        # One one-click token per user: connecting again replaces the earlier one.
        ExtensionToken.objects.filter(user=user, name=CONNECT_TOKEN_NAME, is_active=True).update(is_active=False)
        token, raw = ExtensionToken.create_token(user, CONNECT_TOKEN_NAME, scopes=CONNECT_SCOPES)
        record(request=request, actor=user, action="accounts.extension_connect.exchange",
               target=f"extension_token:{token.pk}", result="allowed", status_code=200,
               reason="browser extension connected with a one-time code")
        return Response({"success": True, "data": {"token": raw, "id": token.pk, "scopes": token.scopes,
                                                    "expires_at": token.expires_at},
                         "message": "", "errors": None})

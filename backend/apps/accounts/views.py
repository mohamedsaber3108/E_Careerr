import logging
import uuid

from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.core.mail import send_mail
from django.conf import settings
from django.db import transaction
from django.template.loader import render_to_string
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from apps.accounts.mfa import IsStaffMFA
from apps.accounts.cookie_auth import (
    attach_cookies, clear_auth_cookies, cookie_mode, csrf_token_for, enforce_csrf, token_payload,
)
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.throttling import AnonRateThrottle, SimpleRateThrottle
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.exceptions import TokenError
from drf_spectacular.utils import extend_schema, OpenApiResponse
from apps.accounts.models import User
from apps.accounts.serializers import (
    RegisterSerializer,
    LoginSerializer,
    UserMeSerializer,
    ChangePasswordSerializer,
    PasswordResetRequestSerializer,
    PasswordResetConfirmSerializer,
    AvatarUploadSerializer,
)
from apps.events.emitter import emit
from apps.events.types import (
    USER_REGISTERED, USER_LOGGED_IN, USER_LOGGED_OUT, USER_PROFILE_UPDATED
)

from apps.accounts.session_revocation import revoke_refresh_tokens  # noqa: E402
from apps.core.throttles import FailClosedAnonRateThrottle  # noqa: E402
from apps.core.utils import get_client_ip  # noqa: E402
from apps.legal.services import record_acceptance, signup_policy_versions  # noqa: E402

logger = logging.getLogger(__name__)


class AuthRateThrottle(FailClosedAnonRateThrottle):
    """Limit on the sign-in, sign-up and password endpoints, per client address.

    Fails closed: 429 with Retry-After when the cache is unreachable (apps/core/throttles.py).
    Unlike AnonRateThrottle this also counts requests that carry a valid Authorization header. Otherwise anyone with
    one free account could attach its token and try passwords on other accounts without limit."""

    scope = "auth"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


def get_tokens_for_user(user, mfa=False, sess_start=None):
    """New token pair. `sess_start` carries the sign-in time of a session that continues (MFA enrolment on a live
    token), so the absolute session limit is not reset; without it the sign-in time is now."""
    refresh = RefreshToken.for_user(user)
    from apps.accounts import admin_session

    admin_session.stamp(refresh, sess_start)  # P01: the sign-in time, kept through every refresh
    if mfa:
        # Spec 01 task 2.1: set only after a TOTP or recovery code passed.
        refresh["mfa"] = True
    return {
        "refresh": str(refresh),
        "access": str(refresh.access_token),
    }


def _acceptance_ip(request):
    """The client address for the acceptance row, or None when the forwarded header is not an address."""
    import ipaddress

    try:
        return str(ipaddress.ip_address((get_client_ip(request) or "").strip()))
    except ValueError:
        return None


@extend_schema(tags=["Auth"])
class RegisterView(APIView):
    """POST /api/v1/auth/register/ — Create a new user account."""

    permission_classes = [AllowAny]
    throttle_classes = [AuthRateThrottle]

    @extend_schema(
        request=RegisterSerializer,
        responses={201: UserMeSerializer},
        summary="Register a new user",
    )
    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        policies = signup_policy_versions(str(request.data.get("locale") or "en"))
        if policies is None:
            return Response(
                {"success": False, "data": None, "errors": {"code": "policies_not_published"},
                 "message": "New accounts are not open yet: the Terms or the Privacy Policy is not published."},
                status=status.HTTP_409_CONFLICT,
            )
        try:
            with transaction.atomic():  # an account never exists without its two acceptance rows
                user = serializer.save()
                for version in policies:
                    record_acceptance(user=user, policy_version=version, method="signup",
                                      ip_address=_acceptance_ip(request),
                                      user_agent=request.META.get("HTTP_USER_AGENT", ""))
            # Emit USER_REGISTERED event
            try:
                emit(
                    event_type=USER_REGISTERED,
                    category="user",
                    user=user,
                    target_type="user",
                    target_id=str(user.id),
                    data={"email": user.email, "source": "register_view"},
                    request=request,
                )
            except Exception:
                logger.warning("register event emit failed", exc_info=True)
            try:  # Email Center: an invited person who signs up marks the invitation accepted (never blocks sign-up)
                from apps.emails.center_service import accept_for_user

                accept_for_user(user, str(request.data.get("invite") or "") or None)
            except Exception:
                logger.warning("invitation accept failed", exc_info=True)
            tokens = get_tokens_for_user(user)
            user_data = UserMeSerializer(user, context={"request": request}).data
            return attach_cookies(Response(
                {
                    "success": True,
                    "data": {"user": user_data, **token_payload(request, tokens)},
                    "message": "Account created successfully.",
                    "errors": None,
                },
                status=status.HTTP_201_CREATED,
            ), tokens)
        except Exception:
            error_id = uuid.uuid4().hex[:12]
            logger.exception("Registration error id=%s", error_id)
            return Response(
                {"success": False, "data": None, "errors": {"code": "registration_failed", "error_id": error_id},
                 "message": "The account could not be created. Please try again."},
                status=status.HTTP_400_BAD_REQUEST,
            )


def _audit_failed_login(request, errors) -> None:
    """One audit row per failed sign-in. Holds no password or token: the email is hashed and masked."""
    import hashlib

    from apps.core import audit
    from apps.core.exports import mask_email

    try:
        raw = request.data.get("email") if hasattr(request.data, "get") else None
        email = raw.strip().lower() if isinstance(raw, str) else ""
        digest = hashlib.sha256(email.encode()).hexdigest()[:16] if email else ""
        fields = sorted(errors.keys()) if hasattr(errors, "keys") else []
        audit.record(
            request=request,
            actor=None,
            action="failed login /api/v1/auth/login/",
            target=f"login:{digest}" if digest else "",
            result="denied",
            status_code=400,
            reason=("invalid: " + ",".join(str(f) for f in fields))[:500],
            after={"email": mask_email(email)} if email else None,
        )
    except Exception:  # auditing must never change the sign-in answer
        logger.exception("failed_login_audit_error")


@extend_schema(tags=["Auth"])
class LoginView(APIView):
    """POST /api/v1/auth/login/ — Login with email + password, receive JWT tokens."""

    permission_classes = [AllowAny]
    throttle_classes = [AuthRateThrottle]

    @extend_schema(
        request=LoginSerializer,
        summary="Login with email and password",
    )
    def post(self, request):
        serializer = LoginSerializer(data=request.data, context={"request": request})
        try:
            serializer.is_valid(raise_exception=True)
        except ValidationError as exc:
            _audit_failed_login(request, exc.detail)
            raise
        user = serializer.validated_data["user"]

        # Carry an anonymous visitor's cookie-consent choice forward onto
        # their account (directive: never re-prompt a choice they already
        # made, but never invent/broaden consent either). Best-effort and
        # silent: only acts if the browser actually sent a Django session
        # cookie matching an earlier anonymous CookieConsent row; this is a
        # pure JWT auth flow with no Django session login, so there's no
        # guarantee a session cookie is present on this request at all —
        # that's fine, the user just sees the banner again in that case.
        try:
            from apps.legal.services import sync_anonymous_cookie_consent_to_user
            sync_anonymous_cookie_consent_to_user(
                user=user, session_key=request.session.session_key,
            )
        except Exception:
            logger.warning("views.post: suppressed error", exc_info=True)

        # First sign-in of this account (must run before the sign-in event below is stored)
        try:
            from apps.analytics import product_events

            product_events.first_login(user, request)
        except Exception:
            logger.warning("views.post: suppressed error", exc_info=True)

        # Emit USER_LOGGED_IN event
        try:
            emit(
                event_type=USER_LOGGED_IN,
                category="user",
                user=user,
                target_type="user",
                target_id=str(user.id),
                data={"source": "login_view"},
                request=request,
            )
        except Exception:
            logger.warning("views.post: suppressed error", exc_info=True)
        from apps.accounts import mfa as _mfa

        if _mfa.mfa_required_setting() and _mfa.is_staff_user(user) and _mfa.has_confirmed_device(user):
            return Response(
                {
                    "success": True,
                    "data": {"mfa_required": True, "mfa_token": _mfa.make_login_token(user)},
                    "message": "Enter the code from your authenticator app.",
                    "errors": None,
                }
            )
        tokens = get_tokens_for_user(user)
        user_data = UserMeSerializer(user, context={"request": request}).data
        return attach_cookies(Response(
            {
                "success": True,
                "data": {"user": user_data, **token_payload(request, tokens)},
                "message": "Logged in successfully.",
                "errors": None,
            }
        ), tokens)


@extend_schema(tags=["Auth"])
class LogoutView(APIView):
    """POST /api/v1/auth/logout/ — Blacklist the refresh token."""

    permission_classes = [IsAuthenticated]

    @extend_schema(summary="Logout and invalidate refresh token")
    def post(self, request):
        refresh_token = request.data.get("refresh")
        from_cookie = False
        if not refresh_token and cookie_mode():
            refresh_token = request.COOKIES.get(settings.AUTH_COOKIE_REFRESH)
            from_cookie = bool(refresh_token)
        if not refresh_token:
            return Response(
                {"success": False, "data": None, "message": "Refresh token required.", "errors": None},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if from_cookie:
            enforce_csrf(request)  # the cookie rides along on cross-site requests, so check it
        try:
            token = RefreshToken(refresh_token)
            token.blacklist()
            # Emit USER_LOGGED_OUT event
            try:
                emit(
                    event_type=USER_LOGGED_OUT,
                    category="user",
                    user=request.user,
                    target_type="user",
                    target_id=str(request.user.id),
                    data={"source": "logout_view"},
                    request=request,
                )
            except Exception:
                logger.warning("views.post: suppressed error", exc_info=True)
        except TokenError as e:
            return Response(
                {"success": False, "data": None, "message": str(e), "errors": None},
                status=status.HTTP_400_BAD_REQUEST,
            )
        response = Response(
            {"success": True, "data": None, "message": "Logged out successfully.", "errors": None}
        )
        if cookie_mode():
            clear_auth_cookies(response)
        return response


@extend_schema(tags=["Auth"])
class TokenRefreshView(APIView):
    """POST /api/v1/auth/token/refresh/ — Get a new access token using a refresh token."""

    permission_classes = [AllowAny]

    @extend_schema(summary="Refresh access token")
    def post(self, request):
        refresh_token = request.data.get("refresh")
        from_cookie = False
        if not refresh_token and cookie_mode():
            refresh_token = request.COOKIES.get(settings.AUTH_COOKIE_REFRESH)
            from_cookie = bool(refresh_token)
        if not refresh_token:
            return Response(
                {"success": False, "data": None, "message": "Refresh token required.", "errors": None},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if from_cookie:
            enforce_csrf(request)
            return self._rotate(request, refresh_token)
        try:
            token = RefreshToken(refresh_token)
            new_access = str(token.access_token)
            new_refresh = str(token)
            return Response(
                {
                    "success": True,
                    "data": {"access": new_access, "refresh": new_refresh},
                    "message": "Token refreshed.",
                    "errors": None,
                }
            )
        except TokenError as e:
            return Response(
                {"success": False, "data": None, "message": "Invalid or expired refresh token.", "errors": None},
                status=status.HTTP_401_UNAUTHORIZED,
            )


    def _rotate(self, request, refresh_token):
        """Cookie mode: blacklist the old refresh token and issue a new pair (claims such as mfa are kept)."""
        try:
            old = RefreshToken(refresh_token)
            user = User.objects.filter(pk=old.get("user_id"), is_active=True).first()
            if user is None:
                raise TokenError("User not found.")
            try:
                old.blacklist()
            except AttributeError:
                pass
            old.set_jti()
            old.set_exp()
            old.set_iat()
            # Register the rotated token so revoke_refresh_tokens (password reset/change) can blacklist it.
            from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
            from rest_framework_simplejwt.utils import datetime_from_epoch
            OutstandingToken.objects.create(
                user=user, jti=old["jti"], token=str(old), created_at=old.current_time,
                expires_at=datetime_from_epoch(old["exp"]),
            )
            tokens = {"access": str(old.access_token), "refresh": str(old)}
        except TokenError:
            response = Response(
                {"success": False, "data": None, "message": "Invalid or expired refresh token.", "errors": None},
                status=status.HTTP_401_UNAUTHORIZED,
            )
            clear_auth_cookies(response)
            return response
        return attach_cookies(Response(
            {"success": True, "data": token_payload(request, tokens), "message": "Token refreshed.", "errors": None}
        ), tokens)


@extend_schema(tags=["Auth"])
class CsrfView(APIView):
    """GET /api/v1/auth/csrf/ - Sets the CSRF cookie and returns the token for the X-CSRFToken header."""

    permission_classes = [AllowAny]

    @extend_schema(summary="Get a CSRF token (cookie mode)")
    def get(self, request):
        return Response({"success": True, "data": {"csrf": csrf_token_for(request)}, "message": "", "errors": None})


@extend_schema(tags=["Auth"])
class PasswordResetRequestView(APIView):
    """POST /api/v1/auth/password/reset/ — Send a password reset email."""

    permission_classes = [AllowAny]
    throttle_classes = [AuthRateThrottle]

    @extend_schema(
        request=PasswordResetRequestSerializer,
        summary="Request a password reset email",
    )
    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"].lower()
        # Always return 200 to avoid user enumeration
        try:
            user = User.objects.get(email=email, is_deleted=False)
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            frontend_url = getattr(settings, "FRONTEND_URL", "http://localhost:5173")
            reset_link = f"{frontend_url}/reset-password?uid={uid}&token={token}"
            html_message = render_to_string(
                "emails/password_reset.html",
                {"user": user, "reset_link": reset_link},
            )
            send_mail(
                subject="Reset your USAM password",
                message=f"Click to reset your password: {reset_link}",
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[email],
                html_message=html_message,
                fail_silently=True,
            )
        except User.DoesNotExist:
            pass
        except Exception:
            logger.exception("Password reset email error")

        return Response(
            {
                "success": True,
                "data": None,
                "message": "If an account exists with that email, a reset link has been sent.",
                "errors": None,
            }
        )


@extend_schema(tags=["Auth"])
class PasswordResetConfirmView(APIView):
    """POST /api/v1/auth/password/reset/confirm/ — Confirm password reset with token."""

    permission_classes = [AllowAny]
    throttle_classes = [AuthRateThrottle]

    @extend_schema(
        request=PasswordResetConfirmSerializer,
        summary="Confirm password reset",
    )
    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            uid = force_str(urlsafe_base64_decode(serializer.validated_data["uid"]))
            user = User.objects.get(pk=uid)
        except (User.DoesNotExist, ValueError, TypeError):
            return Response(
                {"success": False, "data": None, "message": "Invalid reset link.", "errors": None},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not default_token_generator.check_token(user, serializer.validated_data["token"]):
            return Response(
                {"success": False, "data": None, "message": "Reset link is invalid or has expired.", "errors": None},
                status=status.HTTP_400_BAD_REQUEST,
            )
        user.set_password(serializer.validated_data["new_password"])
        user.save()
        revoke_refresh_tokens(user)  # whoever held a session before the reset is signed out
        return Response(
            {"success": True, "data": None, "message": "Password reset successfully.", "errors": None}
        )


@extend_schema(tags=["Users"])
class MeView(APIView):
    """GET/PATCH/DELETE /api/v1/users/me/ — Current user profile."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: UserMeSerializer}, summary="Get current user profile")
    def get(self, request):
        serializer = UserMeSerializer(request.user, context={"request": request})
        return Response(
            {"success": True, "data": serializer.data, "message": "", "errors": None}
        )

    @extend_schema(request=UserMeSerializer, responses={200: UserMeSerializer}, summary="Update profile")
    def patch(self, request):
        serializer = UserMeSerializer(
            request.user, data=request.data, partial=True, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        # Emit USER_PROFILE_UPDATED event
        try:
            emit(
                event_type=USER_PROFILE_UPDATED,
                category="user",
                user=request.user,
                target_type="user",
                target_id=str(request.user.id),
                data={"source": "me_view", "fields": list(request.data.keys())},
                request=request,
            )
        except Exception:
            logger.warning("views.patch: suppressed error", exc_info=True)
        serializer.save()
        return Response(
            {"success": True, "data": serializer.data, "message": "Profile updated.", "errors": None}
        )

    @extend_schema(summary="Soft-delete current user account")
    def delete(self, request):
        request.user.soft_delete()
        return Response(
            {"success": True, "data": None, "message": "Account deleted.", "errors": None},
            status=status.HTTP_204_NO_CONTENT,
        )


@extend_schema(tags=["Users"])
class AvatarUploadView(APIView):
    """POST /api/v1/users/me/avatar/ — Upload a profile avatar."""

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        request=AvatarUploadSerializer,
        responses={200: UserMeSerializer},
        summary="Upload or replace avatar",
    )
    def post(self, request):
        serializer = AvatarUploadSerializer(
            request.user, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        user_data = UserMeSerializer(request.user, context={"request": request}).data
        return Response(
            {"success": True, "data": user_data, "message": "Avatar updated.", "errors": None}
        )


@extend_schema(tags=["Users"])
class ChangePasswordView(APIView):
    """POST /api/v1/users/me/change-password/ — Change password (requires current)."""

    permission_classes = [IsAuthenticated]

    @staticmethod
    def _current_refresh(request):
        """The caller's own refresh token: the body field, or in cookie mode the refresh cookie."""
        refresh = request.data.get("refresh")
        if not refresh and cookie_mode():
            refresh = request.COOKIES.get(settings.AUTH_COOKIE_REFRESH)
        return refresh

    @extend_schema(request=ChangePasswordSerializer, summary="Change password")
    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        request.user.set_password(serializer.validated_data["new_password"])
        request.user.save()
        # Other sessions end. Send the current refresh token as "refresh" to keep this one.
        revoke_refresh_tokens(request.user, keep_refresh=self._current_refresh(request))
        return Response(
            {"success": True, "data": None, "message": "Password changed successfully.", "errors": None}
        )


@extend_schema(tags=["Auth"])
class EmailVerifyView(APIView):
    """GET /api/v1/auth/verify-email/<key>/ — Confirm email via allauth key."""

    permission_classes = [AllowAny]
    throttle_classes = [AuthRateThrottle]

    @extend_schema(summary="Verify email address")
    def get(self, request, key):
        from allauth.account.models import EmailConfirmationHMAC
        try:
            confirmation = EmailConfirmationHMAC.from_key(key)
            confirmation.confirm(request)
            return Response(
                {"success": True, "data": None, "message": "Email verified successfully.", "errors": None}
            )
        except Exception:
            return Response(
                {"success": False, "data": None, "message": "Invalid or expired verification link.", "errors": None},
                status=status.HTTP_400_BAD_REQUEST,
            )


@extend_schema(tags=["Auth"])
class ResendVerificationView(APIView):
    """POST /api/v1/auth/resend-verification/ — Resend email verification."""

    permission_classes = [AllowAny]
    throttle_classes = [AuthRateThrottle]

    @extend_schema(summary="Resend email verification link")
    def post(self, request):
        email = request.data.get("email", "").lower()
        if not email:
            return Response(
                {"success": False, "data": None, "message": "Email required.", "errors": None},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            user = User.objects.get(email=email, is_deleted=False)
            from allauth.account.utils import send_email_confirmation
            send_email_confirmation(request, user)
        except User.DoesNotExist:
            pass
        except Exception:
            logger.exception("Resend verification error")
        return Response(
            {"success": True, "data": None, "message": "Verification email sent if account exists.", "errors": None}
        )


@extend_schema(tags=["Auth"])
class GoogleAuthView(APIView):
    """GET /api/v1/auth/social/google/ — Redirect to Google OAuth."""

    permission_classes = [AllowAny]

    @extend_schema(summary="Initiate Google OAuth login")
    def get(self, request):
        from django.conf import settings as django_settings
        frontend_url = getattr(django_settings, "FRONTEND_URL", "http://localhost:5173")
        return Response(
            {
                "success": True,
                "data": {"redirect_url": "/accounts/google/login/"},
                "message": "Redirect to Google OAuth.",
                "errors": None,
            }
        )


@extend_schema(tags=["Auth"])
class GoogleCallbackView(APIView):
    """GET /api/v1/auth/social/google/callback/ — Google OAuth callback info."""

    permission_classes = [AllowAny]

    @extend_schema(summary="Google OAuth callback")
    def get(self, request):
        return Response(
            {
                "success": True,
                "data": None,
                "message": "Use /accounts/google/login/ for Google OAuth.",
                "errors": None,
            }
        )


class AdminUserListView(APIView):
    """GET/POST /api/v1/auth/users/ - Admin user management."""

    permission_classes = [IsAuthenticated, IsStaffMFA]

    @extend_schema(tags=["Admin"], summary="List all users")
    def get(self, request):
        users = User.objects.filter(is_deleted=False)
        data = UserMeSerializer(users, many=True, context={"request": request}).data
        return Response(
            {"success": True, "data": data, "message": "", "errors": None}
        )

    @extend_schema(tags=["Admin"], summary="Create a user")
    def post(self, request):
        email = request.data.get("email", "").lower()
        password = request.data.get("password", "")
        first_name = request.data.get("first_name", "")
        last_name = request.data.get("last_name", "")
        role = request.data.get("role", "jobseeker")
        try:
            user = User.objects.create_user(
                email=email, password=password,
                first_name=first_name, last_name=last_name, role=role,
            )
        except Exception as e:
            return Response(
                {"success": False, "data": None, "message": str(e), "errors": None},
                status=status.HTTP_400_BAD_REQUEST,
            )
        data = UserMeSerializer(user, context={"request": request}).data
        return Response(
            {"success": True, "data": data, "message": "User created.", "errors": None},
            status=status.HTTP_201_CREATED,
        )


class AdminUserDetailView(APIView):
    """PATCH/DELETE /api/v1/auth/users/<pk>/ - Admin user detail management."""

    permission_classes = [IsAuthenticated, IsStaffMFA]

    @extend_schema(tags=["Admin"], summary="Update a user")
    def patch(self, request, pk):
        try:
            user = User.objects.get(pk=pk)
        except User.DoesNotExist:
            return Response(
                {"success": False, "data": None, "message": "User not found.", "errors": None},
                status=status.HTTP_404_NOT_FOUND,
            )
        for field in ("role", "status", "first_name", "last_name"):
            if field in request.data:
                setattr(user, field, request.data[field])
        user.save()
        data = UserMeSerializer(user, context={"request": request}).data
        return Response(
            {"success": True, "data": data, "message": "User updated.", "errors": None}
        )

    @extend_schema(tags=["Admin"], summary="Soft-delete a user")
    def delete(self, request, pk):
        try:
            user = User.objects.get(pk=pk)
        except User.DoesNotExist:
            return Response(
                {"success": False, "data": None, "message": "User not found.", "errors": None},
                status=status.HTTP_404_NOT_FOUND,
            )
        user.soft_delete()
        return Response(
            {"success": True, "data": None, "message": "User deleted.", "errors": None}
        )


class ExtensionTokenListCreateView(APIView):
    """Manage browser extension tokens."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from apps.accounts.extension_tokens import ExtensionToken
        tokens = ExtensionToken.objects.filter(user=request.user)
        data = [
            {
                'id': t.id,
                'name': t.name,
                'prefix': t.token_prefix,
                'scopes': t.scopes,
                'is_active': t.is_active,
                'last_used_at': t.last_used_at,
                'expires_at': t.expires_at,
                'created_at': t.created_at,
            }
            for t in tokens
        ]
        return Response({'success': True, 'data': data, 'message': '', 'errors': None})

    def post(self, request):
        from apps.accounts.extension_tokens import ExtensionToken
        name = request.data.get('name', 'Browser Extension')
        scopes = request.data.get('scopes', ['profile_read', 'jobs_read', 'autofill_log'])
        valid_scopes = {'profile_read', 'jobs_read', 'autofill_log'}
        scopes = [s for s in scopes if s in valid_scopes]
        token_obj, raw_token = ExtensionToken.create_token(
            user=request.user, name=name, scopes=scopes,
        )
        return Response({
            'success': True,
            'data': {
                'id': token_obj.id,
                'name': token_obj.name,
                'token': raw_token,
                'scopes': token_obj.scopes,
                'expires_at': token_obj.expires_at,
            },
            'message': 'Token created. Store it securely — it will not be shown again.',
            'errors': None,
        }, status=status.HTTP_201_CREATED)


class ExtensionTokenRevokeView(APIView):
    """Revoke an extension token."""
    permission_classes = [IsAuthenticated]

    def delete(self, request, token_id):
        from apps.accounts.extension_tokens import ExtensionToken
        try:
            token = ExtensionToken.objects.get(id=token_id, user=request.user)
            token.is_active = False
            token.save(update_fields=['is_active'])
            return Response({'success': True, 'data': None, 'message': 'Token revoked.', 'errors': None})
        except ExtensionToken.DoesNotExist:
            return Response(
                {'success': False, 'data': None, 'message': 'Token not found.', 'errors': None},
                status=status.HTTP_404_NOT_FOUND,
            )


class ExtensionProfileView(APIView):
    """Read-only profile endpoint for the browser extension."""
    permission_classes = [IsAuthenticated]

    def get_authenticators(self):
        from apps.accounts.extension_tokens import ExtensionTokenAuthentication
        return [ExtensionTokenAuthentication()]

    def get(self, request):
        user = request.user
        profile_data = {
            'name': user.get_full_name(),
            'first_name': user.first_name,
            'last_name': user.last_name,
            'email': user.email,
        }
        try:
            cp = user.career_profile
            profile_data.update({
                'skills': cp.skills or [],
                'experience_years': cp.experience_years or 0,
                'current_role': cp.current_role or '',
                'current_company': cp.current_company or '',
                'education': cp.education or [],
                'languages': cp.languages or [],
                'portfolio_url': cp.portfolio_url or '',
                'location': (cp.location or '') if hasattr(cp, 'location') else '',
            })
            # Same sources as quick-apply: phone from the parsed CV, LinkedIn from the user's LinkedIn data.
            # Left out when empty, so the extension never fills a value the user does not have.
            phone = (cp.cv_parsed_data or {}).get('phone', '') if isinstance(cp.cv_parsed_data, dict) else ''
            linkedin = (cp.linkedin_data or {}).get('url', '') if isinstance(cp.linkedin_data, dict) else ''
            if phone:
                profile_data['phone'] = str(phone)
            if linkedin:
                profile_data['linkedin_url'] = str(linkedin)
        except Exception:
            logger.warning("views.get: suppressed error", exc_info=True)
        return Response({'success': True, 'data': profile_data, 'message': '', 'errors': None})

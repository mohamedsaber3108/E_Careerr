from django.urls import path
from apps.accounts.views import (
    RegisterView,
    LoginView,
    LogoutView,
    TokenRefreshView,
    CsrfView,
    PasswordResetRequestView,
    PasswordResetConfirmView,
    EmailVerifyView,
    ResendVerificationView,
    GoogleAuthView,
    GoogleCallbackView,
    MeView,
    ChangePasswordView,
    AdminUserListView,
    AdminUserDetailView,
    ExtensionTokenListCreateView,
    ExtensionTokenRevokeView,
    ExtensionProfileView,
)
from apps.accounts.extension_connect import ExtensionConnectCodeView, ExtensionConnectExchangeView
from apps.accounts.views_gdpr import (
    request_data_export,
    check_export_status,
    list_export_requests,
    request_account_deletion,
    cancel_account_deletion,
    deletion_status,
)

from apps.accounts.views_mfa import (
    MFAStatusView, MFAEnrollView, MFAConfirmView, MFAVerifyView, MFAStepUpView, MFARecoveryCodesView,
)

app_name = "accounts"

urlpatterns = [
    # Core auth
    path("register/", RegisterView.as_view(), name="register"),
    path("login/", LoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("csrf/", CsrfView.as_view(), name="csrf"),

    # Staff MFA (spec 01 task 2)
    path("mfa/status/", MFAStatusView.as_view(), name="mfa-status"),
    path("mfa/enroll/", MFAEnrollView.as_view(), name="mfa-enroll"),
    path("mfa/confirm/", MFAConfirmView.as_view(), name="mfa-confirm"),
    path("mfa/verify/", MFAVerifyView.as_view(), name="mfa-verify"),
    path("mfa/step-up/", MFAStepUpView.as_view(), name="mfa-step-up"),
    path("mfa/recovery-codes/", MFARecoveryCodesView.as_view(), name="mfa-recovery-codes"),

    # Password reset
    path("password/reset/", PasswordResetRequestView.as_view(), name="password-reset-request"),
    path("password/reset/confirm/", PasswordResetConfirmView.as_view(), name="password-reset-confirm"),

    # Email verification
    path("verify-email/<str:key>/", EmailVerifyView.as_view(), name="verify-email"),
    path("resend-verification/", ResendVerificationView.as_view(), name="resend-verification"),

    # Social auth (Google)
    path("social/google/", GoogleAuthView.as_view(), name="social-google"),
    path("social/google/callback/", GoogleCallbackView.as_view(), name="social-google-callback"),

    # Profile & password (test-expected aliases)
    path("me/", MeView.as_view(), name="profile-detail"),
    path("change-password/", ChangePasswordView.as_view(), name="change-password"),

    # Admin user management (test-expected)
    path("users/", AdminUserListView.as_view(), name="user-list"),
    path("users/<int:pk>/", AdminUserDetailView.as_view(), name="user-detail"),

    # Extension tokens (5.4)
    path("extension-tokens/", ExtensionTokenListCreateView.as_view(), name="extension-token-list"),
    path("extension-tokens/<int:token_id>/revoke/", ExtensionTokenRevokeView.as_view(), name="extension-token-revoke"),
    path("extension-connect/code/", ExtensionConnectCodeView.as_view(), name="extension-connect-code"),
    path("extension-connect/exchange/", ExtensionConnectExchangeView.as_view(), name="extension-connect-exchange"),
    path("extension/profile/", ExtensionProfileView.as_view(), name="extension-profile"),

    # Self-service GDPR data export / account deletion (Privacy Center).
    # These views already existed (apps.accounts.views_gdpr) but were never
    # wired into a URLconf — connecting them here is required for the real
    # Privacy Center UI to work end-to-end rather than calling dead endpoints.
    path("data-export/", request_data_export, name="gdpr-data-export-request"),
    # DataExportRequest.id is a BigAutoField pk (UUIDModel adds a separate
    # `uuid` display field but views_gdpr.py queries by `id`), so this must
    # be an int path converter, not uuid.
    path("data-export/<int:request_id>/", check_export_status, name="gdpr-data-export-status"),
    path("data-exports/", list_export_requests, name="gdpr-data-export-list"),
    path("account/deletion-request/", request_account_deletion, name="gdpr-account-deletion-request"),
    path("account/cancel-deletion/", cancel_account_deletion, name="gdpr-account-deletion-cancel"),
    path("account/deletion-status/", deletion_status, name="gdpr-account-deletion-status"),
]

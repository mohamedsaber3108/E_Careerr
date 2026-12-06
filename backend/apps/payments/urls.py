from django.urls import path

from . import views, admin_views, mpgs_views, admin_pricing, entitlement_views, promotion_views

app_name = "payments"

urlpatterns = [
    path("packages/", views.PackageListView.as_view(), name="packages"),
    path("checkout/", views.CheckoutView.as_view(), name="checkout"),
    path("mpgs/session/", mpgs_views.MpgsSessionView.as_view(), name="mpgs-session"),
    path("orders/<str:reference>/", views.OrderStatusView.as_view(), name="order-status"),
    path("transactions/", views.transaction_history, name="transactions"),
    path("wallet/", views.wallet_view, name="wallet"),
    path("promotions/preview/", promotion_views.PreviewView.as_view(), name="promotion-preview"),
    path("trials/start/", promotion_views.TrialStartView.as_view(), name="trial-start"),
    path("student-verification/", promotion_views.StudentVerificationView.as_view(), name="student-verification"),
    path("referrals/me/", promotion_views.MyReferralView.as_view(), name="referral-me"),
    path("referrals/claim/", promotion_views.ReferralClaimView.as_view(), name="referral-claim"),
    path("entitlements/me/", entitlement_views.MyEntitlementsView.as_view(), name="entitlements-me"),
    path("webhooks/<str:provider>/", views.WebhookView.as_view(), name="webhook"),

    # Admin Financial Control Center (IsAdminRole)
    path("admin/overview/", admin_views.financial_overview, name="admin-overview"),
    path("admin/ledger/", admin_views.ledger_balances, name="admin-ledger"),
    path("admin/reconciliation/", admin_views.reconciliation, name="admin-reconciliation"),
    path("admin/transactions/", admin_views.transactions, name="admin-transactions"),
    path("admin/transactions/export/", admin_views.export_transactions_csv, name="admin-transactions-export"),
    path("admin/refund/", admin_views.issue_refund, name="admin-refund"),
    path("admin/refund-requests/", admin_views.refund_requests, name="admin-refund-requests"),
    path("admin/refund-requests/<str:reference>/decide/", admin_views.refund_request_decide, name="admin-refund-request-decide"),
    path("admin/adjustments/", admin_views.adjustments, name="admin-adjustments"),
    path("admin/adjustments/<str:reference>/decide/", admin_views.adjustment_decide, name="admin-adjustment-decide"),
    path("admin/subscriptions/", admin_views.subscriptions, name="admin-subscriptions"),
    path("admin/transactions/export.xlsx", admin_views.export_transactions_xlsx, name="admin-transactions-xlsx"),
    path("admin/transactions/export.pdf", admin_views.export_transactions_pdf, name="admin-transactions-pdf"),
    path("admin/ai/", admin_views.ai_query, name="admin-ai"),
    path("admin/audit/", admin_views.audit_log, name="admin-audit"),
    path("admin/platforms/", admin_views.platform_registry, name="admin-platforms"),
    path("admin/provider-health/", admin_views.provider_health, name="admin-provider-health"),

    # Spec 07: pricing catalogue, matrix, prices, grants (pricing.manage)
    path("admin/pricing/features/", admin_pricing.FeatureListCreateView.as_view(), name="pricing-features"),
    path("admin/pricing/features/<uuid:uuid>/", admin_pricing.FeatureDetailView.as_view(), name="pricing-feature"),
    path("admin/pricing/plans/", admin_pricing.PlanListCreateView.as_view(), name="pricing-plans"),
    path("admin/pricing/plans/<uuid:uuid>/", admin_pricing.PlanDetailView.as_view(), name="pricing-plan"),
    path("admin/pricing/plans/<uuid:uuid>/matrix/", admin_pricing.PlanMatrixView.as_view(), name="pricing-matrix"),
    path("admin/pricing/plans/<uuid:uuid>/prices/", admin_pricing.PlanPriceView.as_view(), name="pricing-prices"),
    path("admin/pricing/grants/", admin_pricing.GrantListCreateView.as_view(), name="pricing-grants"),
    path("admin/pricing/grants/<uuid:uuid>/", admin_pricing.GrantRevokeView.as_view(), name="pricing-grant"),
    path("admin/pricing/settings/", admin_pricing.SettingsView.as_view(), name="pricing-settings"),
    path("admin/pricing/subject/<str:subject_type>/<str:subject_id>/", admin_pricing.SubjectEntitlementsView.as_view(),
         name="pricing-subject"),
]

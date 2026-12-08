from django.urls import path
from apps.core.admin_views import (
    FeatureFlagListView,
    FeatureFlagDetailView,
    ActivityLogListView,
    MediaListView,
    MediaDetailView,
    PlatformConfigView,
)
from apps.core.engine_health_view import EngineHealthView
from apps.core.admin_api_views import (
    SystemHealthView,
    ScraperDashboardView,
    AICostDashboardView,
    VerificationResultView,
    VerificationOverrideView,
    SourceControlView,
    AdminCompanyListView,
    AdminCompanyDetailView,
    TalentPoolAdminView,
    UserTimelineView,
    CompanyTimelineView,
    RecommendationDiagnosticsView,
    GDPRAdminDashboardView,
    GDPRExportActionView,
    GDPRDeleteActionView,
    DecisionSupportAlertsView,
    CeleryBeatListView,
    CeleryBeatToggleView,
    AdminSearchView,
    SubscriptionPlanListView,
    SubscriptionPlanDetailView,
    CompanySubscriptionListView,
    CompanySubscriptionDetailView,
    AdminCopilotChatView,
    AdminUserListView,
    AdminInterviewStatsView,
    AdminRashidStatsView,
    AdminNotificationStatsView,
    AdminCsvImportView,
    AdminBroadcastNotificationView,
)
from apps.jobs.template_views import JobTemplateDownloadView
from apps.core.admin_api_health import SystemHealthSummaryView
from apps.notifications.admin_campaign_views import (
    SendDetailView, SendListCreateView, TemplateDetailView, TemplateListCreateView, TemplateTestView,
)
from apps.monitoring.security_views import (
    DrillListCreateView, ScanListView, SecuritySummaryListView, SecuritySummaryRowsView,
)
from apps.monitoring.issue_views import IssueDetailView, IssueListCreateView, TestRunHistoryView
from apps.monitoring.admin_incident_views import IncidentActionView, IncidentDetailView, IncidentListCreateView
from apps.jobs.metrics_views import DirectApplyMetricsView
from apps.verification.admin_views import ApplyLinkPolicyView
from apps.core.audit import AuditEventListView
from apps.core.audit_export import AuditEventExportView
from apps.core.mfa_admin_views import StaffMFAResetView
from apps.intelligence.config_views import (
    AIBudgetDetailView, AIBudgetView, AIConfigView, AICredentialDetailView, AICredentialListCreateView,
    AICredentialTestView, AIEnabledView, AIRouteDetailView, AIRouteListCreateView, AIUsageView,
)
from apps.core.admin_user_views import (
    AdminUserDetailView, AdminUserFeatureGrantEndView, AdminUserFeatureGrantView, AdminUserNoteView,
    AdminUserPasswordResetView, AdminUserPlanEndView, AdminUserPlanView, AdminUserReactivateView,
    AdminUserSuspendView,
)
from apps.core.admin_ops_views import (
    AdminMeView, ApprovalBulkDecideView, ApprovalDecideView, ApprovalListView, MyApprovalsView, NotificationActionView,
    NotificationListView, NotificationSummaryView,
)
from apps.core.export_views import (
    ExportDownloadView, ExportLinkView, ExportListCreateView, ExportPreviewView,
)
from apps.core.flag_override_views import FlagOverrideDetailView, FlagOverrideListCreateView
from apps.core.custom_role_views import (
    CustomRoleCloneView, CustomRoleDetailView, CustomRoleListCreateView,
    CustomRolePreviewView, CustomRoleResetView, PermissionHoldersView,
)
from apps.core.admin_api_analytics import (
    DashboardView, DictionaryView, ReportDetailView, ReportListCreateView, ReportRunView,
    SegmentDetailView, SegmentListCreateView, SegmentPreviewView,
    WinbackDraftCreateView, WinbackDraftDetailView, WinbackDraftSubmitView, WinbackOverviewView,
)
from apps.core.role_views import (
    AdminRolesView,
    AdminRoleAssignmentCreateView,
    AdminRoleAssignmentDetailView,
)

from apps.core.admin_api_companies import (
    AdminCompanyOverviewView, AdminCompanyReactivateView, AdminCompanySuspendView, AdminCompanyVerificationDecisionView,
    AdminCompanyVerificationListView,
)
from apps.core.admin_api_candidates import (
    AdminCandidateDetailView, AdminCandidateDropOffsView, AdminCandidateNudgeView,
)
from apps.core import admin_api_sources as src_api
from apps.core import admin_api_blocklist as blocklist_api
from apps.core.admin_api_integrations import IntegrationsView
from apps.intelligence import admin_agent_console as agent_console
from apps.core import admin_api_cms as cms_api
from apps.core import admin_api_saved_views as saved_api
from apps.core import admin_api_redirects as redirects_api
from apps.core import admin_api_denies as denies_api
from apps.core import admin_api_preferences as prefs_api
from apps.core import admin_api_home as home_api
from apps.core import admin_api_search_trends as trends_api
from apps.jobs.admin_bulk import BulkModerateView

urlpatterns = [
    # Spec 04 company administration
    path("company-verifications/", AdminCompanyVerificationListView.as_view(), name="admin-company-verifications"),
    path("company-verifications/<int:profile_id>/decision/", AdminCompanyVerificationDecisionView.as_view(),
         name="admin-company-verification-decision"),
    path("companies/<uuid:uuid>/suspend/", AdminCompanySuspendView.as_view(), name="admin-company-suspend"),
    path("companies/<uuid:uuid>/overview/", AdminCompanyOverviewView.as_view(), name="admin-company-overview"),
    path("companies/<uuid:uuid>/reactivate/", AdminCompanyReactivateView.as_view(), name="admin-company-reactivate"),
    # Spec 04 candidate administration
    path("candidates/drop-offs/", AdminCandidateDropOffsView.as_view(), name="admin-candidate-dropoffs"),
    path("candidates/<int:user_id>/", AdminCandidateDetailView.as_view(), name="admin-candidate-detail"),
    path("candidates/<int:user_id>/nudge/", AdminCandidateNudgeView.as_view(), name="admin-candidate-nudge"),
    # Existing routes
    path("feature-flags/", FeatureFlagListView.as_view(), name="feature-flags-list"),
    path("feature-flags/<uuid:uuid>/", FeatureFlagDetailView.as_view(), name="feature-flags-detail"),
    path("feature-flags/<uuid:uuid>/overrides/", FlagOverrideListCreateView.as_view(), name="feature-flag-overrides"),
    path("feature-flags/<uuid:uuid>/overrides/<int:override_id>/", FlagOverrideDetailView.as_view(), name="feature-flag-override"),
    path("activity-logs/", ActivityLogListView.as_view(), name="activity-logs-list"),
    path("media/", MediaListView.as_view(), name="media-list"),
    path("media/<uuid:uuid>/", MediaDetailView.as_view(), name="media-detail"),
    path("jobs/template/", JobTemplateDownloadView.as_view(), name="job-template-download"),
    path("direct-apply/metrics/", DirectApplyMetricsView.as_view(), name="direct-apply-metrics"),
    path("apply-link-policy/", ApplyLinkPolicyView.as_view(), name="admin-apply-link-policy"),
    path("audit/", AuditEventListView.as_view(), name="audit-events"),
    path("audit/export/", AuditEventExportView.as_view(), name="audit-events-export"),
    path("roles/", AdminRolesView.as_view(), name="admin-roles"),
    path("ai-config/", AIConfigView.as_view(), name="admin-ai-config"),
    path("ai-config/enabled/", AIEnabledView.as_view(), name="admin-ai-enabled"),
    path("ai-config/credentials/", AICredentialListCreateView.as_view(), name="admin-ai-credentials"),
    path("ai-config/credentials/test/", AICredentialTestView.as_view(), name="admin-ai-credential-test"),
    path("ai-config/credentials/<int:cred_id>/", AICredentialDetailView.as_view(), name="admin-ai-credential"),
    path("ai-config/routes/", AIRouteListCreateView.as_view(), name="admin-ai-routes"),
    path("ai-config/routes/<int:route_id>/", AIRouteDetailView.as_view(), name="admin-ai-route"),
    path("ai-config/budgets/", AIBudgetView.as_view(), name="admin-ai-budgets"),
    path("ai-config/budgets/<int:budget_id>/", AIBudgetDetailView.as_view(), name="admin-ai-budget"),
    path("ai-config/usage/", AIUsageView.as_view(), name="admin-ai-usage"),
    path("me/", AdminMeView.as_view(), name="admin-me"),
    path("users/<int:user_id>/", AdminUserDetailView.as_view(), name="admin-user-detail"),
    path("users/<int:user_id>/suspend/", AdminUserSuspendView.as_view(), name="admin-user-suspend"),
    path("users/<int:user_id>/reactivate/", AdminUserReactivateView.as_view(), name="admin-user-reactivate"),
    path("users/<int:user_id>/password-reset/", AdminUserPasswordResetView.as_view(), name="admin-user-pwreset"),
    path("users/<int:user_id>/notes/", AdminUserNoteView.as_view(), name="admin-user-notes"),
    path("users/<int:user_id>/plan/", AdminUserPlanView.as_view(), name="admin-user-plan"),
    path("users/<int:user_id>/plan/<uuid:sub_uuid>/", AdminUserPlanEndView.as_view(), name="admin-user-plan-end"),
    path("users/<int:user_id>/feature-grants/", AdminUserFeatureGrantView.as_view(), name="admin-user-grants"),
    path("users/<int:user_id>/feature-grants/<int:override_id>/", AdminUserFeatureGrantEndView.as_view(), name="admin-user-grant-end"),
    path("approvals/", ApprovalListView.as_view(), name="admin-approvals"),
    path("approvals/bulk-decide/", ApprovalBulkDecideView.as_view(), name="admin-approvals-bulk-decide"),
    path("approvals/mine/", MyApprovalsView.as_view(), name="admin-approvals-mine"),
    path("approvals/<int:approval_id>/decide/", ApprovalDecideView.as_view(), name="admin-approval-decide"),
    path("system-health/summary/", SystemHealthSummaryView.as_view(), name="admin-system-health"),
    path("campaigns/templates/", TemplateListCreateView.as_view(), name="admin-campaign-templates"),
    path("campaigns/templates/<int:template_id>/", TemplateDetailView.as_view(), name="admin-campaign-template"),
    path("campaigns/templates/<int:template_id>/test/", TemplateTestView.as_view(), name="admin-campaign-template-test"),
    path("campaigns/sends/", SendListCreateView.as_view(), name="admin-campaign-sends"),
    path("campaigns/sends/<int:send_id>/", SendDetailView.as_view(), name="admin-campaign-send"),
    path("security/summaries/", SecuritySummaryListView.as_view(), name="admin-security-summaries"),
    path("security/summaries/<int:run_id>/rows/", SecuritySummaryRowsView.as_view(), name="admin-security-summary-rows"),
    path("scans/", ScanListView.as_view(), name="admin-scans"),
    path("drills/", DrillListCreateView.as_view(), name="admin-drills"),
    path("issues/", IssueListCreateView.as_view(), name="admin-issues"),
    path("issues/<int:issue_id>/", IssueDetailView.as_view(), name="admin-issue"),
    path("test-runs/", TestRunHistoryView.as_view(), name="admin-test-runs"),
    path("incidents/", IncidentListCreateView.as_view(), name="admin-incidents"),
    path("incidents/<int:incident_id>/", IncidentDetailView.as_view(), name="admin-incident"),
    path("incidents/<int:incident_id>/action/", IncidentActionView.as_view(), name="admin-incident-action"),
    path("notifications/", NotificationListView.as_view(), name="admin-notifications"),
    path("notifications/summary/", NotificationSummaryView.as_view(), name="admin-notifications-summary"),
    path("notifications/<int:notification_id>/action/", NotificationActionView.as_view(), name="admin-notification-action"),
    path("exports/", ExportListCreateView.as_view(), name="admin-exports"),
    path("exports/preview/", ExportPreviewView.as_view(), name="admin-exports-preview"),
    path("exports/<int:job_id>/link/", ExportLinkView.as_view(), name="admin-export-link"),
    path("exports/<int:job_id>/download/", ExportDownloadView.as_view(), name="admin-export-download"),
    path("users/<int:user_id>/mfa-reset/", StaffMFAResetView.as_view(), name="admin-mfa-reset"),
    path("roles/custom/", CustomRoleListCreateView.as_view(), name="admin-custom-roles"),
    path("roles/custom/<int:role_id>/", CustomRoleDetailView.as_view(), name="admin-custom-role"),
    path("roles/custom/<int:role_id>/clone/", CustomRoleCloneView.as_view(), name="admin-custom-role-clone"),
    path("roles/custom/<int:role_id>/reset/", CustomRoleResetView.as_view(), name="admin-custom-role-reset"),
    path("roles/custom/<int:role_id>/preview/", CustomRolePreviewView.as_view(), name="admin-custom-role-preview"),
    path("roles/permissions/<str:code>/holders/", PermissionHoldersView.as_view(), name="admin-permission-holders"),
    path("roles/assignments/", AdminRoleAssignmentCreateView.as_view(), name="admin-role-assign"),
    path("roles/assignments/<int:assignment_id>/", AdminRoleAssignmentDetailView.as_view(), name="admin-role-revoke"),
    path("platform-config/", PlatformConfigView.as_view(), name="platform-config"),
    # 03-scraping: Source console
    path("scraping/sources/", src_api.SourceListCreateView.as_view(), name="scraping-sources"),
    path("scraping/sources/<uuid:source_uuid>/", src_api.SourceDetailView.as_view(), name="scraping-source"),
    path("scraping/sources/<uuid:source_uuid>/test/", src_api.SourceTestView.as_view(), name="scraping-source-test"),
    path("scraping/sources/<uuid:source_uuid>/pause/", src_api.SourcePauseView.as_view(), name="scraping-source-pause"),
    path("scraping/sources/<uuid:source_uuid>/resume/", src_api.SourceResumeView.as_view(), name="scraping-source-resume"),
    path("scraping/sources/<uuid:source_uuid>/archive/", src_api.SourceArchiveView.as_view(), name="scraping-source-archive"),
    path("scraping/sources/<uuid:source_uuid>/run/", src_api.SourceRunNowView.as_view(), name="scraping-source-run"),
    path("scraping/sources/propose/", src_api.SourceProposeView.as_view(), name="scraping-source-propose"),
    path("scraping/sources/from-url/", src_api.SourceFromUrlView.as_view(), name="scraping-source-from-url"),
    path("scraping/coverage/", src_api.CoverageView.as_view(), name="scraping-coverage"),
    path("scraping/identity/merge-candidates/", src_api.MergeCandidatesView.as_view(), name="scraping-merge-candidates"),
    path("scraping/identity/merge/", src_api.CompanyMergeView.as_view(), name="scraping-company-merge"),
    path("scraping/quality/", src_api.QualityStatusView.as_view(), name="scraping-quality"),
    path("scraping/proposals/", src_api.ProposalListView.as_view(), name="scraping-proposals"),
    path("scraping/proposals/<uuid:proposal_uuid>/dismiss/", src_api.ProposalDismissView.as_view(), name="scraping-proposal-dismiss"),
    path("blocklist/domains/", blocklist_api.BlockedDomainListCreateView.as_view(), name="blocklist-domains"),
    path("blocklist/domains/<uuid:entry_uuid>/deactivate/", blocklist_api.BlockedDomainDeactivateView.as_view(), name="blocklist-deactivate"),
    path("blocklist/domains/<uuid:entry_uuid>/activate/", blocklist_api.BlockedDomainActivateView.as_view(), name="blocklist-activate"),
    path("scraping/quotas/", src_api.QuotaView.as_view(), name="scraping-quotas"),
    path("scraping/queue/", src_api.QueueView.as_view(), name="scraping-queue"),
    path("scraping/runs/", src_api.RunHistoryView.as_view(), name="scraping-runs"),
    path("scraping/dead-letter/", src_api.DeadLetterListView.as_view(), name="scraping-dead-letter"),
    path("scraping/dead-letter/<uuid:dl_uuid>/retry/", src_api.DeadLetterRetryView.as_view(), name="scraping-dl-retry"),
    path("scraping/dead-letter/<uuid:dl_uuid>/dismiss/", src_api.DeadLetterDismissView.as_view(), name="scraping-dl-dismiss"),
    path("scraping/analytics/", src_api.AnalyticsView.as_view(), name="scraping-analytics"),
    path("scraping/backfill/", src_api.BackfillView.as_view(), name="scraping-backfill"),
    path("scraping/stop-all/", src_api.StopAllView.as_view(), name="scraping-stop-all"),
    path("scraping/identity/conflicts/", src_api.IdentityConflictListView.as_view(), name="scraping-identity-conflicts"),
    path("scraping/identity/conflicts/<uuid:conflict_uuid>/resolve/", src_api.IdentityConflictResolveView.as_view(), name="scraping-identity-resolve"),
    path("scraping/pending-review/", src_api.PendingReviewListView.as_view(), name="scraping-pending-review"),
    path("scraping/pending-review/<uuid:job_uuid>/decide/", src_api.PendingReviewDecideView.as_view(), name="scraping-pending-decide"),
    path("scraping/identity/aliases/", src_api.CompanyAliasView.as_view(), name="scraping-identity-aliases"),
    path("scraping/source-health/", src_api.SourceHealthView.as_view(), name="scraping-source-health"),

    # 04-candidate-company-admin task 5: CMS
    path("cms/blocks/", cms_api.BlockListCreateView.as_view(), name="cms-blocks"),
    path("cms/blocks/<uuid:block_uuid>/", cms_api.BlockDetailView.as_view(), name="cms-block"),
    path("cms/blocks/<uuid:block_uuid>/versions/", cms_api.VersionCreateView.as_view(), name="cms-versions"),
    path("cms/blocks/<uuid:block_uuid>/versions/<int:number>/approve/", cms_api.VersionApproveView.as_view(),
         name="cms-version-approve"),
    path("cms/blocks/<uuid:block_uuid>/versions/<int:number>/publish/", cms_api.VersionPublishView.as_view(),
         name="cms-version-publish"),
    path("cms/blocks/<uuid:block_uuid>/rollback/", cms_api.BlockRollbackView.as_view(), name="cms-rollback"),

    # P01: saved views per staff user
    path("saved-views/", saved_api.SavedViewListCreateView.as_view(), name="admin-saved-views"),
    path("saved-views/<uuid:view_uuid>/", saved_api.SavedViewDetailView.as_view(), name="admin-saved-view"),
    path("jobs/bulk-moderate/", BulkModerateView.as_view(), name="admin-jobs-bulk-moderate"),
    path("roles/denies/", denies_api.DenyListCreateView.as_view(), name="admin-permission-denies"),
    path("roles/denies/<int:deny_id>/", denies_api.DenyDetailView.as_view(), name="admin-permission-deny"),
    path("me/preferences/", prefs_api.PreferencesView.as_view(), name="admin-me-preferences"),
    path("home/", home_api.HomeTilesView.as_view(), name="admin-home-tiles"),
    path("search-trends/", trends_api.SearchTrendsView.as_view(), name="admin-search-trends"),
    path("search-trends/export/", trends_api.SearchTrendsExportView.as_view(), name="admin-search-trends-export"),
    path("search-trends/summary/", trends_api.SearchTrendsSummaryView.as_view(), name="admin-search-trends-summary"),
    # P01: redirect manager
    path("redirects/", redirects_api.RedirectListCreateView.as_view(), name="admin-redirects"),
    path("redirects/<uuid:redirect_uuid>/", redirects_api.RedirectDetailView.as_view(), name="admin-redirect"),

    # Phase 7a: New admin API endpoints
    path("system-health/", SystemHealthView.as_view(), name="system-health"),
    path("integrations/", IntegrationsView.as_view(), name="integrations-registry"),
    # Phase I: per-engine health/observability for enriched engines
    path("engine-health/", EngineHealthView.as_view(), name="engine-health"),
    path("scraper-dashboard/", ScraperDashboardView.as_view(), name="scraper-dashboard-api"),
    path("ai-costs/", AICostDashboardView.as_view(), name="ai-costs-api"),
    path("verification/<uuid:job_uuid>/", VerificationResultView.as_view(), name="verification-result"),
    path("verification/<uuid:job_uuid>/override/", VerificationOverrideView.as_view(), name="verification-override"),
    path("sources/<uuid:source_uuid>/control/", SourceControlView.as_view(), name="source-control"),
    path("companies/", AdminCompanyListView.as_view(), name="admin-companies-list"),
    path("companies/<uuid:uuid>/", AdminCompanyDetailView.as_view(), name="admin-companies-detail"),
    path("talent-pools/", TalentPoolAdminView.as_view(), name="admin-talent-pools"),
    path("users/<int:user_id>/timeline/", UserTimelineView.as_view(), name="user-timeline"),
    path("companies/<uuid:company_uuid>/timeline/", CompanyTimelineView.as_view(), name="company-timeline"),
    path("recommendations/diagnostics/", RecommendationDiagnosticsView.as_view(), name="recommendation-diagnostics"),
    path("gdpr/dashboard/", GDPRAdminDashboardView.as_view(), name="gdpr-dashboard"),
    path("gdpr/export/", GDPRExportActionView.as_view(), name="gdpr-export-action"),
    path("gdpr/delete/", GDPRDeleteActionView.as_view(), name="gdpr-delete-action"),

    # Final pass: decision-support alerts
    path("alerts/", DecisionSupportAlertsView.as_view(), name="decision-support-alerts"),

    # Phase 7b: New admin API endpoints
    path("celery-beat/", CeleryBeatListView.as_view(), name="celery-beat-list"),
    path("celery-beat/<int:task_id>/toggle/", CeleryBeatToggleView.as_view(), name="celery-beat-toggle"),
    path("search/", AdminSearchView.as_view(), name="admin-search"),
    path("plans/", SubscriptionPlanListView.as_view(), name="subscription-plans-list"),
    path("plans/<uuid:uuid>/", SubscriptionPlanDetailView.as_view(), name="subscription-plans-detail"),
    path("subscriptions/", CompanySubscriptionListView.as_view(), name="company-subscriptions-list"),
    path("subscriptions/<uuid:uuid>/", CompanySubscriptionDetailView.as_view(), name="company-subscriptions-detail"),
    path("copilot/chat/", AdminCopilotChatView.as_view(), name="admin-copilot-chat"),
    path("copilot/tools/", agent_console.AgentToolsView.as_view(), name="admin-copilot-tools"),
    path("copilot/duties/", agent_console.AgentDutiesView.as_view(), name="admin-copilot-duties"),

    # Phase 7c: New admin dashboard endpoints
    path("users/", AdminUserListView.as_view(), name="admin-users-list"),
    path("interviews/stats/", AdminInterviewStatsView.as_view(), name="admin-interviews-stats"),
    path("rashid/stats/", AdminRashidStatsView.as_view(), name="admin-rashid-stats"),
    path("notifications/stats/", AdminNotificationStatsView.as_view(), name="admin-notifications-stats"),
    path("csv-import/", AdminCsvImportView.as_view(), name="admin-csv-import"),
    path("notifications/broadcast/", AdminBroadcastNotificationView.as_view(), name="admin-notifications-broadcast"),

    # Spec 08 task 4: analytics console
    path("analytics/dashboards/<str:name>/", DashboardView.as_view(), name="admin-analytics-dashboard"),
    path("analytics/dictionary/", DictionaryView.as_view(), name="admin-analytics-dictionary"),
    path("analytics/segments/", SegmentListCreateView.as_view(), name="admin-analytics-segments"),
    path("analytics/segments/preview/", SegmentPreviewView.as_view(), name="admin-analytics-segment-preview"),
    path("analytics/segments/<int:segment_id>/", SegmentDetailView.as_view(), name="admin-analytics-segment"),
    path("analytics/reports/", ReportListCreateView.as_view(), name="admin-analytics-reports"),
    path("analytics/reports/<int:report_id>/", ReportDetailView.as_view(), name="admin-analytics-report"),
    path("analytics/reports/<int:report_id>/run/", ReportRunView.as_view(), name="admin-analytics-report-run"),
    # Spec 08 task 5: win-back (behind the winback switch)
    path("analytics/winback/", WinbackOverviewView.as_view(), name="admin-analytics-winback"),
    path("analytics/winback/drafts/", WinbackDraftCreateView.as_view(), name="admin-analytics-winback-draft-create"),
    path("analytics/winback/drafts/<int:draft_id>/", WinbackDraftDetailView.as_view(), name="admin-analytics-winback-draft"),
    path("analytics/winback/drafts/<int:draft_id>/submit/", WinbackDraftSubmitView.as_view(), name="admin-analytics-winback-submit"),
]

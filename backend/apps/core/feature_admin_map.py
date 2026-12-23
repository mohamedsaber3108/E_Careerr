"""Feature-to-admin-screen map (ADM-19).

For every feature key in docs/go-live/feature_inventory.json this module names the Django admin (Unfold) screens that
control it, or writes down the gap. The data is explicit and was written by reading the admin code, not page titles.

A screen is a string with a prefix:
    "model:app.Model"   a ModelAdmin registered on admin.site (the list page is admin:<app>_<model>_changelist)
    "url:name"          a custom admin page registered with admin_upgrade.register_admin_view (reverse "admin:<name>")

Every catalogue feature is controlled the same three ways: the global switch is a core.FeatureFlag row with the feature
key (shown on the payments.Feature list), limits are the plan x feature cells of the pricing matrix, grants are the
payments.Grant rows on the grants page. Admin features are not sold: staff permissions (RBAC) control them.

``problems()`` is used by the command ``feature_admin_map`` and by tests_feature_admin_map.py.
Add a feature to the inventory and the check fails until it has an entry here.
"""
from __future__ import annotations

from dataclasses import dataclass

SWITCH = "Global switch: payments.Feature list (core.FeatureFlag row with the feature key)"
MATRIX = "Plan x feature cell in the pricing matrix"
GRANTS = "Grants page (payments.Grant)"
RBAC = "Staff permission (RBAC), not a package"
ROLES = "Role assignment (core.AdminRoleAssignment)"

CATALOGUE = ("model:payments.Feature", "url:pricing_matrix", "url:pricing_grants")


@dataclass(frozen=True)
class Entry:
    screens: tuple[str, ...] = ()
    on_off: str = ""
    limits: str = ""
    grants: str = ""
    gap: str = ""


def cat(*screens: str, flag: str = "", gap: str = "") -> Entry:
    """A sold feature: catalogue switch, matrix limits and grants, plus its own data screens."""
    on_off = SWITCH
    extra: tuple[str, ...] = ()
    if flag:
        on_off += f"; also flag {flag} (core.FeatureFlag list)"
        extra = ("model:core.FeatureFlag",)
    return Entry(CATALOGUE + extra + screens, on_off, MATRIX, GRANTS, gap)


def staff(*screens: str, gap: str = "") -> Entry:
    """An admin feature: RBAC, not a package."""
    return Entry(screens, RBAC, "-", ROLES, gap)


def infra(*screens: str, on_off: str = "Always on", gap: str = "") -> Entry:
    return Entry(screens, on_off, "-", "-", gap)


ENTRIES: dict[str, Entry] = {
    # ---- seeker features
    "job_search": cat("model:jobs.Job", "url:admin_jobs", "model:jobs.Source", "model:jobs.Tag"),
    "semantic_search": cat(
        "model:intelligence.AIModelRoute",
        flag="search_semantic",
        gap="No screen shows embedding coverage or the vector backfill state. Only the flag and the embeddings AI route can be set.",
    ),
    "saved_jobs": cat("model:users.SavedJob"),
    "companies_directory": cat("model:jobs.Company", "model:jobs.CompanyAlias", "model:jobs.CompanyEnrichment"),
    "direct_apply_link": cat(
        "model:verification.ApplyLinkSetting", "model:verification.VerificationResult",
        "model:verification.ApprovedATS", "model:verification.BlockedDomain", "model:jobs.ApplyClick",
    ),
    "job_trust_signals": cat(
        "model:jobs.Job", "model:verification.ApplyLinkSetting", "model:verification.VerificationResult",
        gap="The number of reposts from which the warning shows is a server setting (JOB_GHOST_REPOST_THRESHOLD, "
            "default 3), not an admin screen. The switch, the plan cell and grants are in the admin.",
    ),
    "native_quick_apply": cat("model:employers.JobApplication", "model:employers.KnockoutQuestion"),
    "assisted_apply": cat(
        gap="The extension token model (accounts.ExtensionToken) is not registered in the admin: staff cannot list or "
            "revoke tokens. The ATS field selectors live in the extension code, not in an admin screen.",
    ),
    "browser_extension": cat(
        gap="No admin screen for the extension: no token list, no version or kill control beyond the catalogue switch.",
    ),
    "match_score": cat("model:users.JobMatchScore"),
    "match_explanation": cat("model:intelligence.AIModelRoute", "model:intelligence.PromptVersion", "model:jobs.JobAISummary"),
    "daily_picks": cat("model:analytics.DailyPick", "model:users.RecommendationFeedback"),
    "daily_plan": cat("model:analytics.DailyPlanItem", "model:resume.Resume"),
    "company_insight": cat("model:jobs.Company", "model:jobs.Job"),
    "rashid_upgrade_moments": cat("model:payments.Feature", "model:payments.Plan", "model:payments.PlanFeature"),
    "ad_free": cat("model:ads.AdPlacement", "model:ads.AdCreative", "model:ads.AdDailyStat"),
    "monthly_report": cat("model:analytics.MonthlyReport", "model:emails.EmailTemplate"),
    "cv_tailor": cat("model:intelligence.AIModelRoute", "model:intelligence.PromptVersion", "model:intelligence.AIUsage"),
    "cover_letters": cat("model:career.CoverLetter", "model:intelligence.PromptVersion"),
    "resume_builder": cat("model:resume.Resume", "model:resume.ResumeTemplate", "model:resume.ResumeExport",
                          "model:resume.ProfileSection"),
    "ats_score": cat(gap="The ATS score is computed on request and not stored, so no admin data screen exists. "
                         "Only the catalogue switch and plan limits control it."),
    "career_report": cat("model:career.CareerProfile", "model:career.OnboardingProgress"),
    "profile_visibility_boost": cat("model:career.CareerProfile", "model:employers.TalentDiscovery"),
    "career_brain": cat("model:career.CareerBrain", flag="ai_career_brain"),
    "career_goals": cat("model:career.CareerGoal", "model:career.CareerGoalAction", "model:career.CareerLearning",
                        "model:career.LearningResource"),
    "talent_score": cat("model:career.TalentScore"),
    "skills_explorer": cat("model:skills.Skill", "model:skills.Occupation", "model:skills.OccupationSkill",
                           "model:career.CareerUserSkill"),
    "career_graph": cat("model:skills.CareerPath", "model:skills.SkillRelationship"),
    "salary_insights": cat("model:salary.SalaryBenchmark", "model:salary.SalaryData", "model:salary.MarketRate",
                           "model:salary.SalaryInsight", "model:salary.SalaryAlert"),
    "assessments": cat("model:assessment.Assessment", "model:assessment.AssessmentQuestion",
                       "model:assessment.AssessmentTemplate", "model:assessment.AssessmentAttempt",
                       "model:assessment.AssessmentResult", "model:assessment.SkillBadge"),
    "coding_practice": cat("model:interviews.InterviewSession", "model:intelligence.AIModelRoute",
                           gap="Problems are generated by the AI on request: there is no problem bank to edit. "
                               "Coding sessions share the interview session list."),
    "interview_practice_text": cat("model:interviews.InterviewSession", "model:interviews.InterviewQuestion",
                                   "model:career.InterviewSession", "model:intelligence.AIModelRoute"),
    "voice_interviews": cat("model:interviews.InterviewSession", "model:intelligence.AIModelRoute",
                            flag="ai_interview_voice"),
    "rashid_assistant": cat(
        "model:rashid.RashidConfig", "model:rashid.RashidRule", "model:rashid.KnowledgeCollection",
        "model:rashid.KnowledgeDocument", "model:rashid.RashidConversation", "model:rashid.RashidUsage",
        "url:ai_config", "url:ai_chat_history",
    ),
    "rashid_reactions": cat(
        "model:rashid.RashidReactionRule", "model:rashid.RashidReactionMessage", "model:rashid.RashidSeason",
        "model:rashid.RashidReactionConfig", "model:rashid.RashidReactionPrefs", "model:rashid.RashidReactionLog",
    ),
    "rashid_cosmetics": cat(
        "model:rashid.RashidSeason", "model:rashid.RashidReactionPrefs",
        gap="The theme choice screen for people is spec 11 task 7. Until then the switch and the plan cell exist "
            "and the admin edits the seasonal themes (RashidSeason).",
    ),
    "job_alerts": cat("model:users.Alert", "model:emails.EmailTemplate", "model:emails.EmailLog",
                      "model:emails.EmailAccount", "url:email_center_home"),
    "applications_tracker": cat("model:employers.JobApplication"),
    "notification_center": cat("model:notifications.UserNotification", "model:notifications.NotificationPreference",
                               "model:notifications.CampaignTemplate", "model:notifications.CampaignSend",
                               flag="notification_center"),
    "portfolio_analysis": cat("model:core.PortfolioAnalysis", "model:core.GitHubConnection", flag="portfolio_analysis"),
    "billing_checkout": cat(
        "model:payments.Order", "model:payments.Payment", "model:payments.Subscription", "model:payments.Invoice",
        "model:payments.Coupon", "model:payments.Promotion", "model:payments.StudentVerification",
        "url:payments_finance", "url:payments_transactions", flag="PAYMENTS_ENABLED",
    ),
    # ---- company features
    "api_access": cat(gap="The feature is the public API docs pages. No admin screen lists or revokes API users; "
                          "only the catalogue switch and plan limits apply."),
    "job_posts_active": cat(
        "model:employers.JobPosting", "model:employers.JobApplication", "model:employers.KnockoutQuestion",
        gap="The employer dashboard (/app/employer/dashboard) has no admin-set content: it shows data from the "
            "features above. Each one has its own switch.",
    ),
    "candidate_search": cat("model:employers.TalentDiscovery", "url:analytics_candidate"),
    "ai_ranking": cat("model:employers.CandidateRanking", "model:intelligence.AIModelRoute", flag="employer_ai_ranking"),
    "talent_pools": cat("model:employers.TalentPool"),
    "seats": cat("model:employers.EmployerTeamMember"),
    "employer_branding": cat("model:employers.EmployerProfile", "model:jobs.CompanyClaim", "model:jobs.Company",
                             "url:employer_verification_queue"),
    "analytics": cat("model:analytics.Segment", "model:analytics.SavedReport", "url:analytics_company",
                     "url:analytics_report_builder"),
    # ---- admin features
    "admin_users_security": staff(
        "model:accounts.User", "model:core.AdminRoleAssignment", "model:core.CustomRole", "model:core.StaffPermissionDeny",
        "model:core.ApprovalRequest", "model:core.AuditEvent", "model:core.ExportJob",
        "model:accounts.AccountDeletionRequest", "model:accounts.DataExportRequest",
        "url:ops_roles", "url:ops_permissions", "url:ops_approvals", "url:security_centre",
    ),
    "admin_catalogue_flags": staff(
        "model:core.FeatureFlag", "model:core.FeatureOverride", "model:core.PlatformConfig", "model:core.Rule",
        "model:core.SubscriptionPlan", "model:core.CompanySubscription", "model:core.UserSubscription",
        "model:payments.Plan", "model:payments.PricingSetting", "url:pricing_matrix", "url:pricing_grants",
    ),
    "admin_content_data": staff(
        "model:jobs.Job", "model:jobs.Source", "model:jobs.Company", "model:scraper.ScraperRun",
        "model:scraper.SourceProposal", "model:scraper.ScraperDeadLetter", "model:verification.VerificationResult",
        "model:core.CmsBlock", "model:core.Redirect", "model:core.Media", "url:scraper_operations", "url:admin_jobs",
        "url:employer_verification_queue",
    ),
    "admin_ai_control": staff(
        "model:intelligence.AIGatewayConfig", "model:intelligence.AIModelRoute", "model:intelligence.AIProviderCredential",
        "model:intelligence.AIBudget", "model:intelligence.AIUsage", "model:rashid.RashidConfig",
        "url:ai_config", "url:ai_usage", "url:ai_eval", "url:ai_chat_history",
    ),
    "admin_operations": staff(
        "model:django_celery_beat.PeriodicTask", "model:monitoring.HealthCheck", "model:monitoring.Incident",
        "model:monitoring.ErrorLog", "model:notifications.CampaignSend", "model:analytics.WinbackDraft",
        "url:ops_health", "url:ops_notifications", "url:email_center_home", "url:analytics_revenue",
    ),
    "admin_finance": staff(
        "model:payments.LedgerTransaction", "model:payments.LedgerEntry", "model:payments.Refund",
        "model:payments.RefundRequest", "model:payments.Dispute", "model:payments.AdjustmentRequest",
        "url:payments_finance", "url:payments_transactions", "url:payments_reconciliation",
    ),
    "admin_legal": staff(
        "model:legal.PolicyDocument", "model:legal.PolicyVersion", "model:legal.LegalEntityConfig",
        "model:legal.PrivacyRequest", "model:legal.LegalHold", "model:legal.RetentionPolicy",
        "model:legal.ProcessorRecord", "model:legal.IncidentReport", "model:legal.ConsentPurpose",
        "model:legal.CookieCategory",
    ),
    # ---- infra
    "identity_account": infra(
        "model:accounts.User", "model:account.EmailAddress", "model:accounts.AccountDeletionRequest",
        "model:accounts.DataExportRequest", "model:users.UserProfile",
        gap="The seeker dashboard (/app/dashboard) has no admin-set content: it shows data from other features. "
            "Each one has its own switch.",
    ),
    "legal_public": infra("model:legal.PolicyDocument", "model:legal.PolicyVersion", "model:legal.ConsentPurpose",
                          "model:legal.CookieCategory", "model:legal.CookieConsent"),
    "marketing_site": infra("model:core.CmsBlock", "model:core.Redirect", "url:cms_preview"),
    "platform_plumbing": infra("url:golive_checks", "url:ops_health", "model:monitoring.HealthCheck",
                               "model:emails.EmailLog"),
}


# ---------------------------------------------------------------- resolving


def _admin_urls():
    """Import the URL conf first: it registers every ModelAdmin and custom admin view."""
    import config.urls  # noqa: F401
    from django.contrib import admin
    from django.urls import NoReverseMatch, reverse
    return admin, reverse, NoReverseMatch


def resolve(screen: str) -> str | None:
    """The admin path of a screen, or None when it does not resolve."""
    admin, reverse, NoReverseMatch = _admin_urls()
    kind, _, name = screen.partition(":")
    try:
        if kind == "model":
            from django.apps import apps
            model = apps.get_model(name)
            if model not in admin.site._registry:
                return None
            return reverse(f"admin:{model._meta.app_label}_{model._meta.model_name}_changelist")
        if kind == "url":
            return reverse(f"admin:{name}")
    except (LookupError, ValueError, NoReverseMatch):
        return None
    return None


def feature_rows(inv: dict) -> list[dict]:
    return list(inv["features"]) + list(inv["infra"])


def problems(inv: dict) -> list[str]:
    out: list[str] = []
    rows = feature_rows(inv)
    keys = {r["key"] for r in rows}
    for key in sorted(keys - set(ENTRIES)):
        out.append(f"{key}: no entry in apps/core/feature_admin_map.py (add screens or a written gap)")
    for key in sorted(set(ENTRIES) - keys):
        out.append(f"{key}: entry for a feature that is not in the go-live inventory")
    for row in rows:
        entry = ENTRIES.get(row["key"])
        if entry is None:
            continue
        if not entry.screens and not entry.gap:
            out.append(f"{row['key']}: no screen and no gap text")
        for screen in entry.screens:
            if resolve(screen) is None:
                out.append(f"{row['key']}: {screen} does not resolve to a registered admin screen")
        if row.get("flag") and "model:core.FeatureFlag" not in entry.screens:
            out.append(f"{row['key']}: has flag {row['flag']} but no model:core.FeatureFlag screen")
        if row.get("in_catalogue_yaml") and "url:pricing_matrix" not in entry.screens:
            out.append(f"{row['key']}: catalogue feature without the pricing matrix screen")
    return out


# ---------------------------------------------------------------- document


def _cell(text: str) -> str:
    return (text or "-").replace("|", "/").replace("\n", " ")


def render_markdown(inv: dict) -> str:
    rows = feature_rows(inv)
    mapped = sum(1 for r in rows if ENTRIES[r["key"]].screens)
    gaps = [r for r in rows if ENTRIES[r["key"]].gap]
    lines = [
        "# Feature to admin screen map",
        "",
        "GENERATED by `python manage.py feature_admin_map --write` from `backend/apps/core/feature_admin_map.py` "
        "and `docs/go-live/feature_inventory.json`. Do not edit by hand: edit the mapping and rerun.",
        "",
        f"Features: {len(rows)}. With at least one admin screen: {mapped}. With a written gap: {len(gaps)}.",
        "",
        "| Feature | Admin screens | On/off | Limits | Grants | Gap |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        e = ENTRIES[r["key"]]
        screens = "<br>".join(f"`{resolve(s)}`" for s in e.screens) or "-"
        label = r.get("label") or r["key"]
        lines.append(f"| {_cell(label)} (`{r['key']}`) | {screens} | {_cell(e.on_off)} | {_cell(e.limits)} "
                     f"| {_cell(e.grants)} | {_cell(e.gap)} |")
    return "\n".join(lines) + "\n"

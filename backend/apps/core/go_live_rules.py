"""Go-live surface rules (spec 10): the ONE place that maps a surface to a catalogue/inventory key.

Surfaces: api route prefix, frontend route (exact), Celery beat task (exact), browser-extension file (exact),
AI task name (exact), notification type (exact). The longest matching api prefix wins; a trailing * is implied.

A new route, beat task, extension script, AI task or notification type must get a rule here, in the same PR.
Then run `python manage.py go_live_inventory --write` to regenerate docs/go-live/feature_inventory.json and
`python manage.py go_live_inventory --check` to confirm nothing is unmapped. Used by the command and by
tests_go_live_registry.py, so both always agree. The key must exist in the inventory (label, kind) -- add it there
(docs/go-live/feature_inventory.json "features" or "infra") when you create a new feature.
"""
from __future__ import annotations

from fnmatch import fnmatchcase

# (surface, key) pairs per kind, grouped by key. Keep one line per surface.
RULES: dict[str, list[tuple[str, str]]] = {
    "api": [
        ("api/v1/jobs/", "job_search"),
        ("api/v1/public/stats", "job_search"),              # numbers on the public pages
        ("api/v1/search/", "job_search"),
        ("api/v1/vectors/", "semantic_search"),
        ("api/v1/search/similar-jobs", "semantic_search"),
        ("api/v1/jobs/<slug:slug>/similar", "semantic_search"),
        ("api/v1/profile/jobs/<int:job_id>/similar", "semantic_search"),
        ("api/v1/jobs/saved", "saved_jobs"),
        ("api/v1/jobs/<slug:slug>/save", "saved_jobs"),
        ("api/v1/users/me/saved-jobs", "saved_jobs"),
        ("api/v1/jobs/companies", "companies_directory"),
        ("api/v1/jobs/sources", "companies_directory"),
        ("api/v1/jobs/tags", "companies_directory"),
        ("api/v1/jobs/<slug:slug>/apply", "direct_apply_link"),
        ("api/v1/employer/quick-apply", "native_quick_apply"),
        ("api/v1/jobs/<slug:slug>/submit-application", "native_quick_apply"),
        ("api/v1/auth/extension/", "assisted_apply"),
        ("api/v1/auth/extension-tokens", "assisted_apply"),
        ("api/v1/career/jobs/<uuid:job_id>/match-breakdown", "match_score"),
        ("api/v1/profile/jobs/<int:job_id>/match-breakdown", "match_score"),
        ("api/v1/profile/matches", "match_score"),
        ("api/v1/profile/profile/calculate_matches", "match_score"),
        ("api/v1/jobs/<uuid:job_id>/match-explanation", "match_explanation"),
        ("api/v1/analytics/daily-plan", "daily_plan"),  # spec 14 E2
        ("api/v1/jobs/companies/<slug:slug>/insight", "company_insight"),  # spec 14 E4
        ("api/v1/ads", "ad_free"),  # FT-17: sponsored cards; served only while the master switch `ads` is on
        ("api/v1/analytics/monthly-report", "monthly_report"),  # FT-18
        ("api/v1/career/recommendations", "daily_picks"),
        ("api/v1/profile/recommendations", "daily_picks"),
        ("api/v1/search/recommendations", "daily_picks"),
        ("api/v1/search/train-recommendation-model", "daily_picks"),
        ("api/v1/career/cv-tailor", "cv_tailor"),
        ("api/v1/career/jobs/<uuid:job_id>/tailor", "cv_tailor"),
        ("api/v1/career/cover-letter", "cover_letters"),
        ("api/v1/resume/", "resume_builder"),
        ("api/v1/career/cv/", "resume_builder"),
        ("api/v1/career/ats-score", "ats_score"),
        ("api/v1/employer/postings/<uuid:posting_id>/ats-analysis", "ats_score"),
        ("api/v1/career/onboarding", "career_report"),
        ("api/v1/career/profile", "career_report"),
        ("api/v1/career/completeness", "career_report"),
        ("api/v1/career/discoverability", "profile_visibility_boost"),
        ("api/v1/career/career-brain", "career_brain"),
        ("api/v1/career/goals", "career_goals"),
        ("api/v1/career/goals-list", "career_goals"),
        ("api/v1/career/goals-detail", "career_goals"),
        ("api/v1/career/learning", "career_goals"),
        ("api/v1/career/interview-sessions", "career_goals"),
        ("api/v1/career/talent-score", "talent_score"),
        ("api/v1/career/scores", "talent_score"),
        ("api/v1/career/score-breakdown", "talent_score"),
        ("api/v1/career/score-trends", "talent_score"),
        ("api/v1/skills/skills", "skills_explorer"),
        ("api/v1/skills/occupations", "skills_explorer"),
        ("api/v1/career/skills", "skills_explorer"),
        ("api/v1/career/skill-gap", "skills_explorer"),
        ("api/v1/skills/graph", "career_graph"),
        ("api/v1/skills/career-paths", "career_graph"),
        ("api/v1/intelligence/graph", "career_graph"),
        ("api/v1/salary/", "salary_insights"),
        ("api/v1/assessment/", "assessments"),
        ("api/v1/interviews/coding-", "coding_practice"),
        ("api/v1/interviews/", "interview_practice_text"),
        ("api/v1/interviews/<int:pk>/voice-answer", "voice_interviews"),
        ("api/v1/interviews/<int:pk>/question-audio", "voice_interviews"),
        ("api/v1/rashid/", "rashid_assistant"),
        ("api/v1/rashid/reactions", "rashid_reactions"),
        ("api/v1/rashid/upgrade-moment", "rashid_upgrade_moments"),  # spec 14 E11  # spec 11: what the browser reads to watch for a stuck step
        ("api/v1/intelligence/rashid", "rashid_assistant"),
        ("api/v1/jobs/<slug:slug>/ask-rashid", "rashid_assistant"),
        ("api/v1/users/me/alerts", "job_alerts"),
        ("api/v1/users/me/applications", "applications_tracker"),
        ("api/v1/jobs/tracker", "applications_tracker"),
        ("api/v1/notifications/", "notification_center"),
        ("api/v1/users/me/notifications", "notification_center"),
        ("api/v1/core/github", "portfolio_analysis"),
        ("api/v1/core/portfolio", "portfolio_analysis"),
        ("api/v1/core/contact", "marketing_site"),
        ("api/v1/payments/checkout", "billing_checkout"),
        ("api/v1/payments/mpgs", "billing_checkout"),
        ("api/v1/payments/orders", "billing_checkout"),
        ("api/v1/payments/packages", "billing_checkout"),
        ("api/v1/payments/transactions", "billing_checkout"),
        ("api/v1/payments/wallet", "billing_checkout"),
        ("api/v1/payments/webhooks", "billing_checkout"),
        ("api/v1/payments/catalogue", "billing_checkout"),
        ("api/v1/payments/entitlements", "billing_checkout"),
        ("api/v1/payments/promotions", "billing_checkout"),
        ("api/v1/payments/referrals", "billing_checkout"),
        ("api/v1/payments/student-verification", "billing_checkout"),
        ("api/v1/payments/trials", "billing_checkout"),
        ("api/docs", "api_access"),
        ("api/redoc", "api_access"),
        ("api/schema", "api_access"),
        ("api/v1/employer/jobs", "job_posts_active"),
        ("api/v1/employer/applications", "job_posts_active"),
        ("api/v1/employer/connections", "job_posts_active"),
        ("api/v1/employer/talent-discoveries", "candidate_search"),
        ("api/v1/employer/rankings", "ai_ranking"),
        ("api/v1/employer/talent-pools", "talent_pools"),
        ("api/v1/employer/team", "seats"),
        ("api/v1/employer/profile", "employer_branding"),
        ("api/v1/employer/company-claims", "employer_branding"),
        ("api/v1/employer/companies", "employer_branding"),
        ("api/v1/employer/register", "employer_branding"),
        ("api/v1/employer/", "employer_branding"),
        ("api/v1/employer/profile/analytics", "analytics"),
        ("api/v1/admin-api/users", "admin_users_security"),
        ("api/v1/admin-api/roles", "admin_users_security"),
        ("api/v1/admin-api/approvals", "admin_users_security"),
        ("api/v1/admin-api/audit", "admin_users_security"),
        ("api/v1/admin-api/exports", "admin_users_security"),
        ("api/v1/admin-api/gdpr", "admin_users_security"),
        ("api/v1/admin-api/activity-logs", "admin_users_security"),
        ("api/v1/admin-api/me", "admin_users_security"),
        ("api/v1/admin-api/alerts", "admin_users_security"),
        ("api/v1/admin-api/notifications", "admin_users_security"),
        ("api/v1/core/gdpr", "admin_users_security"),
        ("api/v1/admin-api/feature-flags", "admin_catalogue_flags"),
        ("api/v1/admin-api/plans", "admin_catalogue_flags"),
        ("api/v1/admin-api/subscriptions", "admin_catalogue_flags"),
        ("api/v1/admin-api/platform-config", "admin_catalogue_flags"),
        ("api/v1/core/feature-flags", "admin_catalogue_flags"),
        ("api/v1/core/plans", "admin_catalogue_flags"),
        ("api/v1/core/rules", "admin_catalogue_flags"),
        ("api/v1/core/public-switches", "admin_catalogue_flags"),
        ("api/v1/core/feature-maturity", "admin_catalogue_flags"),
        ("api/v1/admin-api/companies", "admin_content_data"),
        ("api/v1/admin-api/company-verifications", "admin_content_data"),
        ("api/v1/admin-api/csv-import", "admin_content_data"),
        ("api/v1/admin-api/direct-apply", "admin_content_data"),
        ("api/v1/admin-api/jobs", "admin_content_data"),
        ("api/v1/admin-api/media", "admin_content_data"),
        ("api/v1/admin-api/scraper-dashboard", "admin_content_data"),
        ("api/v1/admin-api/scraping", "admin_content_data"),
        ("api/v1/admin-api/sources", "admin_content_data"),
        ("api/v1/admin-api/verification", "admin_content_data"),
        ("api/v1/admin-api/engine-health", "admin_content_data"),
        ("api/v1/admin-api/search", "admin_content_data"),
        ("api/v1/admin-api/recommendations", "admin_content_data"),
        ("api/v1/admin-api/talent-pools", "admin_content_data"),
        ("api/v1/admin-api/interviews", "admin_content_data"),
        ("api/v1/admin-api/cms", "admin_content_data"),
        ("api/v1/admin-api/candidates", "admin_content_data"),
        ("api/v1/core/cms", "admin_content_data"),
        ("api/v1/admin-api/ai-config", "admin_ai_control"),
        ("api/v1/admin-api/ai-costs", "admin_ai_control"),
        ("api/v1/admin-api/copilot", "admin_ai_control"),
        ("api/v1/admin-api/rashid", "admin_ai_control"),
        ("api/v1/intelligence/", "admin_ai_control"),
        ("api/v1/rashid/admin", "admin_ai_control"),
        ("api/v1/admin-api/celery-beat", "admin_operations"),
        ("api/v1/admin-api/system-health", "admin_operations"),
        ("api/v1/monitoring/", "admin_operations"),
        ("api/v1/analytics/", "admin_operations"),
        ("api/v1/admin-api/analytics", "admin_operations"),
        ("api/v1/payments/admin", "admin_finance"),
        ("api/v1/legal/admin", "admin_legal"),
        ("api/v1/auth/", "identity_account"),
        ("api/v1/users/me/", "identity_account"),
        ("api/v1/users/me/avatar", "identity_account"),
        ("api/v1/users/me/change-password", "identity_account"),
        ("api/v1/profile/", "identity_account"),
        ("api/v1/rashid/my-profile", "identity_account"),
        ("accounts/", "identity_account"),
        ("api/v1/legal/", "legal_public"),
        ("health/", "platform_plumbing"),
        ("sitemap.xml", "platform_plumbing"),
        ("jobs/<slug>/?", "job_search"),                    # gap audit G3: server-side head of the public job page
        ("companies/<slug>/?", "companies_directory"),      # gap audit G3: same for the public company page
        ("media/", "platform_plumbing"),
        ("admin/", "platform_plumbing"),
        ("emails/", "platform_plumbing"),
    ],
    "frontend": [
        ("/app/jobs", "job_search"),
        ("/app/jobs/:id", "job_search"),
        ("/jobs", "job_search"),
        ("/jobs/:id", "job_search"),
        ("/app/saved", "saved_jobs"),
        ("/saved", "saved_jobs"),
        ("/app/companies", "companies_directory"),
        ("/app/companies/:id", "companies_directory"),
        ("/companies/:id", "companies_directory"),
        ("/dev/rasheed-lab", "rashid_assistant"),  # development only: absent from the production build (scan-dist.mjs)
        ("/app/for-you", "daily_picks"),
        ("/app/recommendations", "daily_picks"),
        ("/app/cover-letters", "cover_letters"),
        ("/app/resume", "resume_builder"),
        ("/app/onboarding", "career_report"),
        ("/app/career", "talent_score"),
        ("/app/talent-score", "talent_score"),
        ("/app/skills", "skills_explorer"),
        ("/app/career-graph", "career_graph"),
        ("/app/salary", "salary_insights"),
        ("/app/assessments", "assessments"),
        ("/app/coding-practice", "coding_practice"),
        ("/app/interviews", "interview_practice_text"),
        ("/app/rashid", "rashid_assistant"),
        ("/app/alerts", "job_alerts"),
        ("/alerts", "job_alerts"),
        ("/app/applications", "applications_tracker"),
        ("/app/notifications", "notification_center"),
        ("/app/notification-preferences", "notification_center"),
        ("/app/billing", "billing_checkout"),
        ("/payment/result", "billing_checkout"),  # hosted checkout return page
        ("/app/employer/billing", "billing_checkout"),
        ("/pricing", "billing_checkout"),
        ("/api-docs", "api_access"),
        ("/app/employer/dashboard", "job_posts_active"),
        ("/app/employer/post-job", "job_posts_active"),
        ("/app/employer/jobs/:id/edit", "job_posts_active"),
        ("/app/employer/applicants", "job_posts_active"),
        ("/app/employer/talent-search", "candidate_search"),
        ("/app/employer/talent-pools", "talent_pools"),
        ("/app/employer/team", "seats"),
        ("/app/employer/company", "employer_branding"),
        ("/app/employer/register", "employer_branding"),
        ("/app/employer/analytics", "analytics"),
        ("/admin/*", "admin_users_security"),  # the Django admin (/admin/) is the only admin
        ("/login", "identity_account"),
        ("/reset-password", "identity_account"),
        ("/app/dashboard", "identity_account"),
        ("/app/profile", "identity_account"),
        ("/profile", "identity_account"),
        ("/app/settings", "identity_account"),
        ("/app/privacy-center", "identity_account"),
        ("/legal", "legal_public"),
        ("/legal/:slug", "legal_public"),
        ("/", "marketing_site"),
        ("/features", "marketing_site"),
        ("/for-individuals", "marketing_site"),
        ("/for-businesses", "marketing_site"),
        ("/about", "marketing_site"),
        ("/contact", "marketing_site"),
        ("/help", "marketing_site"),
        ("*", "marketing_site"),
    ],
    "beat": [
        ("apps.scraper.tasks.expire_old_jobs", "job_search"),
        ("apps.skills.tasks.compute_esco_embeddings", "semantic_search"),
        ("apps.jobs.tasks.send_tracker_reminders", "applications_tracker"),
        ("apps.scraper.tasks.verify_apply_urls", "direct_apply_link"),
        ("apps.scraper.tasks.enrich_empty_jobs", "job_search"),
        ("apps.skills.tasks.store_recent_job_skills", "match_score"),
        ("apps.verification.tasks.reverify_visible_jobs", "direct_apply_link"),
        ("apps.verification.tasks.daily_liveness_check", "direct_apply_link"),
        ("apps.verification.tasks.weekly_reverification", "direct_apply_link"),
        ("apps.monitoring.tasks.sample_direct_links", "direct_apply_link"),
        ("apps.career.tasks.batch_recalculate_talent_scores", "talent_score"),
        ("apps.interviews.tasks.mark_stale_interview_sessions_abandoned", "interview_practice_text"),
        ("apps.interviews.tasks.cleanup_orphaned_voice_interview_audio", "voice_interviews"),
        ("apps.rashid.tasks.check_all_user_triggers", "rashid_assistant"),
        ("apps.rashid.tasks.purge_reaction_log", "rashid_reactions"),  # spec 11 reaction log retention
        ("apps.emails.tasks.send_job_alerts", "job_alerts"),
        ("apps.emails.tasks.send_weekly_digest", "job_alerts"),
        ("apps.emails.tasks.send_weekly_career_digest", "job_alerts"),
        ("apps.emails.tasks.send_monthly_career_report", "monthly_report"),  # FT-18
        ("apps.emails.tasks.send_re_engagement_emails", "job_alerts"),
        ("apps.emails.tasks.reset_email_account_counters", "job_alerts"),
        ("apps.emails.tasks.dispatch_center_campaigns", "admin_operations"),
        ("apps.emails.tasks.purge_import_batches", "admin_operations"),
        ("apps.notifications.tasks.send_notification_digest", "notification_center"),
        ("apps.payments.tasks.expire_trials", "billing_checkout"),
        ("apps.payments.tasks.give_rollover_credits", "billing_checkout"),
        ("apps.scraper.tasks.verify_employer_posted_job", "job_posts_active"),
        ("apps.core.tasks.cleanup_old_gdpr_exports", "admin_users_security"),
        ("apps.scraper.tasks.scrape_all_sources", "admin_content_data"),
        ("apps.scraper.tasks.process_career_page_changes", "admin_content_data"),
        ("intelligence.detect_skill_trends", "admin_ai_control"),
        ("intelligence.run_topic_modeling", "admin_ai_control"),
        ("intelligence.admin_agent_duty", "admin_ai_control"),
        ("intelligence.build_ai_cost_daily", "admin_ai_control"),  # spec 13 R2 cost centre
        ("intelligence.poll_ai_batches", "admin_ai_control"),       # spec 13 R6 batch AI
        ("intelligence.purge_semantic_cache", "admin_ai_control"),  # spec 13 R5 semantic cache
        ("intelligence.check_ai_cost_alerts", "admin_ai_control"),  # spec 13 R7 anomaly and margin alerts
        ("apps.events.tasks.aggregate_daily_analytics", "admin_operations"),
        ("apps.monitoring.tasks.run_synthetic_checks", "admin_operations"),
        ("apps.analytics.tasks.resume_winback_sends", "admin_operations"),
        ("apps.analytics.tasks.send_due_reports", "admin_operations"),
        ("apps.monitoring.tasks.send_security_summary", "admin_operations"),
        ("apps.accounts.tasks_gdpr.execute_due_account_deletions", "identity_account"),
        ("apps.accounts.tasks_gdpr.cleanup_expired_exports", "identity_account"),
        ("apps.accounts.tasks_gdpr.enforce_data_retention", "identity_account"),
    ],
    "extension": [
        ("content-ashby.js", "assisted_apply"),
        ("content-greenhouse.js", "assisted_apply"),
        ("content-lever.js", "assisted_apply"),
        ("popup.js", "assisted_apply"),
        ("ats-common.js", "assisted_apply"),
        ("ats-selectors.js", "assisted_apply"),
        ("content-ats.js", "assisted_apply"),
        ("manifest.json", "browser_extension"),
    ],
    "ai_tasks": [
        ("embeddings", "semantic_search"),
        ("fast", "match_explanation"),
        ("reasoning", "cv_tailor"),
        ("reasoning", "interview_practice_text"),
        ("voice_stt", "voice_interviews"),
        ("voice_tts", "voice_interviews"),
        ("chat", "rashid_assistant"),
        ("reasoning", "ai_ranking"),
    ],
    "notifications": [
        ("score_improvement", "talent_score"),
        ("skill_badge", "assessments"),
        ("interview_invite", "interview_practice_text"),
        ("interview_reminder", "interview_practice_text"),
        ("message_response", "rashid_assistant"),
        ("job_match", "job_alerts"),
        ("new_job", "job_alerts"),
        ("weekly_digest", "job_alerts"),
        ("application_update", "applications_tracker"),
        ("profile_view", "notification_center"),
        ("system", "notification_center"),
        ("promotional", "notification_center"),
    ],
}

# Surfaces added by branches that are not merged yet (batch 5). They already map to a key, so the registry gate
# stays green the moment a branch merges. They are NOT written to the inventory file until the surface exists in the
# code (`go_live_inventory --write` promotes each one automatically), and they do not trigger stale-rule warnings.
# After the merge, move the line into RULES (or leave it: both work).
PENDING_RULES: dict[str, list[tuple[str, str]]] = {
    "api": [
        ("api/v1/core/redirects", "marketing_site"),                       # p01 public redirect lookup
        ("api/v1/admin-api/redirects", "admin_content_data"),              # p01
        ("api/v1/admin-api/saved-views", "admin_users_security"),          # p01 staff saved views
        ("api/v1/admin-api/home", "admin_users_security"),                 # p01 admin home
        ("api/v1/admin-api/integrations", "admin_operations"),             # p03
        ("api/v1/admin-api/apply-link-policy", "admin_content_data"),      # p04
        ("api/v1/payments/addons", "billing_checkout"),                    # p09
        ("api/v1/payments/invoices", "billing_checkout"),                  # p09
        ("api/v1/admin-api/campaigns", "admin_operations"),                # p10
        ("api/v1/admin-api/drills", "admin_operations"),                   # p10
        ("api/v1/admin-api/incidents", "admin_operations"),                # p10
        ("api/v1/admin-api/issues", "admin_operations"),                   # p10
        ("api/v1/admin-api/scans", "admin_operations"),                    # p10
        ("api/v1/admin-api/security", "admin_operations"),                 # p10
        ("api/v1/admin-api/test-runs", "admin_operations"),                # p10
        ("robots.txt", "platform_plumbing"),                               # p11 (batch5 integration)
        ("api/v1/admin-api/blocklist", "admin_content_data"),              # p03 blocked job sites (batch5 integration)
        ("api/v1/payments/subscription/cancel-at-period-end", "billing_checkout"),  # p09 (batch5 integration)
    ],
    "frontend": [
        ("/app/referrals", "billing_checkout"),                            # p02
    ],
    "beat": [
        ("apps.payments.student_evidence.purge_student_evidence", "billing_checkout"),   # p02
        ("apps.scraper.tasks.sweep_stale_jobs", "admin_content_data"),                   # p03
        ("apps.payments.tasks.process_renewal_grace", "billing_checkout"),
        ("apps.payments.tasks.run_dunning", "billing_checkout"),
        ("apps.analytics.tasks.refresh_due_segments", "analytics"),               # p09
        ("apps.payments.tasks.reconcile_daily", "billing_checkout"),                     # p09
        ("apps.payments.tasks.send_renewal_reminders", "billing_checkout"),              # p09
        ("apps.analytics.tasks.build_daily_picks", "daily_picks"),                       # p10
        ("apps.monitoring.tasks.sweep_incidents", "admin_operations"),                   # p10
        ("apps.monitoring.tasks.check_system_resources", "admin_operations"),
        ("apps.notifications.tasks.resume_campaign_sends", "admin_operations"),          # p10
        ("apps.payments.price_schedule.activate_due_prices", "billing_checkout"),         # p02 (batch5 integration)
        ("apps.scraper.tasks.dispatch_due_sources", "admin_content_data"),                # p03 (batch5 integration)
        ("apps.scraper.tasks.discover_source_proposals", "admin_content_data"),           # p03 (batch5 integration)
        ("apps.monitoring.tasks.beat_heartbeat", "admin_operations"),                     # p10 (batch5 integration)
    ],
    "extension": [
        ("ats-confirm.js", "assisted_apply"),                              # p04
        ("content-confirm.js", "assisted_apply"),                          # p04
        ("content-site.js", "assisted_apply"),                             # p04
        ("background.js", "assisted_apply"),                               # p04 (batch5 integration)
    ],
}


# AI tasks that are shared plumbing and need no catalogue feature.
INFRA_AI_TASKS: list[str] = ["vision"]


def _matches(pattern: str, value: str) -> bool:
    return fnmatchcase(value, pattern if "*" in pattern else pattern + "*")


def map_surface(kind: str, value: str) -> str | None:
    """Key that owns ``value`` for the surface ``kind``, or None when no rule covers it."""
    best: tuple[int, str] | None = None
    for pattern, key in RULES.get(kind, []) + PENDING_RULES.get(kind, []):
        if kind == "api":
            ok = _matches(pattern, value)
        else:
            ok = pattern == value
        if ok:
            score = len(pattern.replace("*", ""))
            if best is None or score > best[0]:
                best = (score, key)
    return best[1] if best else None


def rule_keys() -> set[str]:
    return {key for table in (RULES, PENDING_RULES) for rules in table.values() for _, key in rules}

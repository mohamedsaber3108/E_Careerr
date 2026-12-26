"""
Celery configuration for background tasks.
"""
import os
from celery import Celery
from celery.schedules import crontab

# Set default Django settings
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.development')

app = Celery('ecareer')

# Load config from Django settings with CELERY_ prefix
app.config_from_object('django.conf:settings', namespace='CELERY')

# Auto-discover tasks from all installed apps
app.autodiscover_tasks()


# Celery Beat schedule
app.conf.beat_schedule = {
    # Scraper tasks
    'scrape-all-sources': {
        'task': 'apps.scraper.tasks.scrape_all_sources',
        'schedule': crontab(minute=0, hour='*/6'),  # Every 6 hours
    },
    # Per-source schedules (cron or "every 30m"); no-op unless scraper_control_center is on
    'dispatch-due-sources': {
        'task': 'apps.scraper.tasks.dispatch_due_sources',
        'schedule': crontab(minute='*/5'),
    },
    # No-op unless the scraper_discovery switch is on: employers found via JobSpy become source proposals
    'discover-source-proposals': {
        'task': 'apps.scraper.tasks.discover_source_proposals',
        'schedule': crontab(minute=0, hour=5, day_of_week=1),
    },
    'verify-apply-urls': {
        'task': 'apps.scraper.tasks.verify_apply_urls',
        'schedule': crontab(minute=0, hour=2),  # 2 AM daily
    },
    # Spec 02 task 5: no-op unless VERIFICATION_REVERIFY_ENABLED is true
    'reverify-visible-jobs': {
        'task': 'apps.verification.tasks.reverify_visible_jobs',
        'schedule': crontab(minute=30),  # Hourly
    },
    # FT-05: in-app reminders from the application board; no-op unless applications_tracker is on
    'send-tracker-reminders': {
        'task': 'apps.jobs.tasks.send_tracker_reminders',
        'schedule': crontab(minute='*/15'),
    },
    # No-op unless the job_quality_sweep switch is on
    'sweep-stale-jobs': {
        'task': 'apps.scraper.tasks.sweep_stale_jobs',
        'schedule': crontab(minute=30, hour=3),  # 3:30 AM daily
    },
    'expire-old-jobs': {
        'task': 'apps.scraper.tasks.expire_old_jobs',
        'schedule': crontab(minute=0, hour=3),  # 3 AM daily
    },
    # Spec 13 R5: delete expired semantic-cache answers
    'purge-ai-semantic-cache': {
        'task': 'intelligence.purge_semantic_cache',
        'schedule': crontab(minute=10, hour=3),
    },
    # Spec 13 R6: read finished batch-AI results (no-op when there are none)
    'poll-ai-batches': {
        'task': 'intelligence.poll_ai_batches',
        'schedule': crontab(minute='*/10'),
    },
    # Spec 13 R2: AI cost per day for the cost centre (derived from AIUsage, safe to rerun)
    'build-ai-cost-daily': {
        'task': 'intelligence.build_ai_cost_daily',
        'schedule': crontab(minute=20, hour=0),  # 00:20 UTC, then hourly catch-up below
    },
    'build-ai-cost-daily-hourly': {
        'task': 'intelligence.build_ai_cost_daily', 'kwargs': {'days_back': 1},
        'schedule': crontab(minute=40),  # today's partial numbers, hourly
    },
    # Spec 13 R7: spend anomaly alert hourly, ten minutes after the hourly cost rebuild; plan-margin alert once a day
    'check-ai-cost-alerts': {
        'task': 'intelligence.check_ai_cost_alerts', 'kwargs': {'margins': False},
        'schedule': crontab(minute=50),
    },
    'check-ai-margin-alerts': {
        'task': 'intelligence.check_ai_cost_alerts', 'kwargs': {'anomaly': False},
        'schedule': crontab(minute=50, hour=3),
    },
    # Admin AI agent duties (reports only; gated by the admin_agent switch)
    'admin-agent-daily-scraping-health': {
        'task': 'intelligence.admin_agent_duty', 'args': ('scraping_health',),
        'schedule': crontab(minute=15, hour=6),
    },
    'admin-agent-daily-broken-links': {
        'task': 'intelligence.admin_agent_duty', 'args': ('broken_links',),
        'schedule': crontab(minute=30, hour=6),
    },
    'admin-agent-weekly-supply-demand': {
        'task': 'intelligence.admin_agent_duty', 'args': ('supply_demand',),
        'schedule': crontab(minute=0, hour=7, day_of_week=1),
    },
    'admin-agent-weekly-conversion': {
        'task': 'intelligence.admin_agent_duty', 'args': ('conversion',),
        'schedule': crontab(minute=10, hour=7, day_of_week=1),
    },
    'admin-agent-weekly-churn-risk': {
        'task': 'intelligence.admin_agent_duty', 'args': ('churn_risk',),
        'schedule': crontab(minute=20, hour=7, day_of_week=1),
    },
    # Email tasks
    'send-job-alerts': {
        'task': 'apps.emails.tasks.send_job_alerts',
        'schedule': crontab(minute=0, hour='*/1'),  # Every hour
    },
    'send-weekly-digest': {
        'task': 'apps.emails.tasks.send_weekly_digest',
        'schedule': crontab(hour=8, minute=0, day_of_week=1),  # Monday 8 AM
    },
    'reset-email-counters': {
        'task': 'apps.emails.tasks.reset_email_account_counters',
        'schedule': crontab(hour=0, minute=0),  # Midnight daily
    },
    'email-center-dispatch': {
        'task': 'apps.emails.tasks.dispatch_center_campaigns',
        'schedule': crontab(minute='*'),  # every minute: the campaign rate limit is per minute
    },
    'email-center-purge-imports': {
        'task': 'apps.emails.tasks.purge_import_batches',
        'schedule': crontab(hour=3, minute=30),  # daily: import batches older than 30 days hold addresses for no reason
    },
    'send-re-engagement': {
        'task': 'apps.emails.tasks.send_re_engagement_emails',
        'schedule': crontab(hour=10, minute=0, day_of_week=0),  # Sunday 10 AM
    },
    # Verification tasks
    'verify-employer-posted-jobs': {
        'task': 'apps.scraper.tasks.verify_employer_posted_job',
        'schedule': crontab(minute=0, hour='*/6'),  # Every 6 hours
    },
    'daily-liveness-check': {
        'task': 'apps.verification.tasks.daily_liveness_check',
        'schedule': crontab(hour=3, minute=0),  # 3 AM daily
    },
    'weekly-reverification': {
        'task': 'apps.verification.tasks.weekly_reverification',
        'schedule': crontab(hour=2, minute=0, day_of_week=0),  # Sunday 2 AM weekly
    },
    # Talent score tasks
    'recalculate-all-talent-scores': {
        'task': 'apps.career.tasks.batch_recalculate_talent_scores',
        'schedule': crontab(hour=2, minute=0, day_of_week=0),  # Sunday 2 AM weekly
    },
    # GDPR tasks
    'cleanup-old-gdpr-exports': {
        'task': 'apps.core.tasks.cleanup_old_gdpr_exports',
        'schedule': crontab(hour=4, minute=0),  # 4 AM daily
    },
    # Directive-mandated gap fix: AccountDeletionRequest rows previously had
    # a scheduled_for date that nothing ever checked. This sweep finds due
    # requests and dispatches the real deletion executor, skipping any user
    # under an active LegalHold.
    'execute-due-account-deletions': {
        'task': 'apps.accounts.tasks_gdpr.execute_due_account_deletions',
        'schedule': crontab(hour=4, minute=30),  # 4:30 AM daily
    },
    'cleanup-expired-gdpr-data-exports': {
        'task': 'apps.accounts.tasks_gdpr.cleanup_expired_exports',
        'schedule': crontab(hour=4, minute=15),  # 4:15 AM daily
    },
    'enforce-data-retention': {
        'task': 'apps.accounts.tasks_gdpr.enforce_data_retention',
        'schedule': crontab(hour=4, minute=45),  # daily; does nothing while the data_retention switch is OFF
    },
    # Intelligence Layer tasks
    'detect-skill-trends': {
        'task': 'intelligence.detect_skill_trends',
        'schedule': crontab(hour=5, minute=0, day_of_week=1),  # Monday 5 AM weekly
    },
    'run-topic-modeling': {
        'task': 'intelligence.run_topic_modeling',
        'schedule': crontab(hour=6, minute=0, day_of_week=1),  # Monday 6 AM weekly
    },
    # Career page change detection
    'process-career-page-changes': {
        'task': 'apps.scraper.tasks.process_career_page_changes',
        'schedule': crontab(minute=0, hour='*/1'),  # Every hour
    },
    # ESCO skill embedding computation (weekly)
    # Jobs whose list has no text (SmartRecruiters, Workday): 200 polite detail requests an hour
    'enrich-empty-jobs': {
        'task': 'apps.scraper.tasks.enrich_empty_jobs',
        'schedule': crontab(minute=20),
    },
    # Safety net: recent jobs stored without skills. Text rules, no model.
    'store-recent-job-skills': {
        'task': 'apps.skills.tasks.store_recent_job_skills',
        'schedule': crontab(minute=40, hour='*/6'),
    },
    'compute-esco-embeddings': {
        'task': 'apps.skills.tasks.compute_esco_embeddings',
        'schedule': crontab(hour=4, minute=0, day_of_week=0),  # Sunday 4 AM
    },
    # Daily analytics aggregation from EventLog
    'aggregate-daily-analytics': {
        'task': 'apps.events.tasks.aggregate_daily_analytics',
        'schedule': crontab(hour=1, minute=0),  # 1 AM daily
    },
    # Notification digest (daily at 9 AM)
    'send-notification-digest': {
        'task': 'apps.notifications.tasks.send_notification_digest',
        'schedule': crontab(hour=9, minute=0),
    },
    # Weekly career digest (Wednesday 8 AM)
    'send-weekly-career-digest': {
        'task': 'apps.emails.tasks.send_weekly_career_digest',
        'schedule': crontab(hour=8, minute=0, day_of_week=3),
    },
    # Monthly career report (FT-18): the 1st of each month, 9 AM. Both switches are OFF until the owner turns them on.
    'send-monthly-career-report': {
        'task': 'apps.emails.tasks.send_monthly_career_report',
        'schedule': crontab(hour=9, minute=0, day_of_month=1),
    },
    # Proactive Rashid coaching triggers (daily at 11 AM)
    'check-user-triggers': {
        'task': 'apps.rashid.tasks.check_all_user_triggers',
        'schedule': crontab(hour=11, minute=0),
    },
    # Spec 11: delete old rows of the Rashid reaction log (30 days, or the longest cooldown if longer)
    'purge-rashid-reaction-log': {
        'task': 'apps.rashid.tasks.purge_reaction_log',
        'schedule': crontab(hour=3, minute=25),
    },
    # Interview session / voice-audio lifecycle cleanup (directive item 17).
    # Previously: no mechanism ever marked a stale in_progress session as
    # abandoned, and raw audio S3 objects could be orphaned on any
    # transcription failure or exception (now fixed at the source in
    # voice_service.speech_to_text's finally block — this sweep is
    # defense-in-depth for anything that still slips through).
    'mark-stale-interview-sessions-abandoned': {
        'task': 'apps.interviews.tasks.mark_stale_interview_sessions_abandoned',
        'schedule': crontab(hour=5, minute=0),  # 5 AM daily
    },
    'cleanup-orphaned-voice-interview-audio': {
        'task': 'apps.interviews.tasks.cleanup_orphaned_voice_interview_audio',
        'schedule': crontab(minute=0, hour='*/1'),  # hourly
    },
    # Spec 07: mark trials past their end date as expired (no-op while promotions are off).
    'expire-trials': {
        'task': 'apps.payments.tasks.expire_trials',
        'schedule': crontab(hour=1, minute=30),  # 1:30 AM daily
    },
    # Upgrade 2026-12: carry unused plan credits into the new month (no-op while `credits_rollover` is off).
    'give-rollover-credits': {
        'task': 'apps.payments.tasks.give_rollover_credits',
        'schedule': crontab(hour=0, minute=40),
    },
    # P09: MPGS money checks. Both no-op while PAYMENTS_ENABLED or their own switch is off.
    'payments-reconcile-daily': {
        'task': 'apps.payments.tasks.reconcile_daily',
        'schedule': crontab(hour=3, minute=15),  # 3:15 AM daily
    },
    'payments-renewal-grace': {
        'task': 'apps.payments.tasks.process_renewal_grace',
        'schedule': crontab(hour=4, minute=0),  # 4:00 AM daily
    },
    'monitoring-system-resources': {  # CPU, memory and disk thresholds raise admin alerts
        'task': 'apps.monitoring.tasks.check_system_resources',
        'schedule': 300.0,
    },
    'payments-dunning': {  # failed-renewal reminders; does nothing while the 'dunning' flag is off
        'task': 'apps.payments.tasks.run_dunning',
        'schedule': crontab(hour=4, minute=30),
    },
    'payments-renewal-reminders': {
        'task': 'apps.payments.tasks.send_renewal_reminders',
        'schedule': crontab(hour=9, minute=0),  # 9:00 AM daily
    },
    # Spec 07: switch on approved prices whose effective date has come.
    'activate-scheduled-prices': {
        'task': 'apps.payments.price_schedule.activate_due_prices',
        'schedule': crontab(minute='*/5'),
    },
    # Spec 07 R4: delete student evidence files 90 days after a rejection or expiry (no-op while promotions are off).
    'purge-student-evidence': {
        'task': 'apps.payments.student_evidence.purge_student_evidence',
        'schedule': crontab(hour=2, minute=15),
    },
}

# Synthetic monitoring (spec 09 req 1.1); tasks also no-op when the flag is off.
from django.conf import settings as _dj_settings  # noqa: E402

if getattr(_dj_settings, 'MONITORING_SECURITY_SUMMARY_ENABLED', False):
    app.conf.beat_schedule.update({
        'monitoring-security-summary': {
            'task': 'apps.monitoring.tasks.send_security_summary',
            'schedule': crontab(minute=5, hour='*/6'),
        },
    })

if getattr(_dj_settings, 'MONITORING_SYNTHETIC_ENABLED', False):
    app.conf.beat_schedule.update({
        'monitoring-synthetic-checks': {
            'task': 'apps.monitoring.tasks.run_synthetic_checks',
            'schedule': crontab(minute='*/5'),
        },
        'monitoring-sample-direct-links': {
            'task': 'apps.monitoring.tasks.sample_direct_links',
            'schedule': crontab(hour=6, minute=30),
        },
    })


# Scheduler heartbeat (AUDIT 12.13): always on; its age shows whether beat is alive.
app.conf.beat_schedule.update({
    'monitoring-beat-heartbeat': {
        'task': 'apps.monitoring.tasks.beat_heartbeat',
        'schedule': crontab(minute='*'),
        # A beat that outlives a dead worker must not pile up one message per minute in the queue.
        'options': {'expires': 60},
    },
})

# Incident center: critical alerts open incidents (no-op while the incident_center switch is off).
app.conf.beat_schedule.update({
    'monitoring-sweep-incidents': {
        'task': 'apps.monitoring.tasks.sweep_incidents',
        'schedule': crontab(minute='*/10'),
    },
})

# Campaigns: continue sends that waited for quiet hours (no-op while the campaigns switch is off).
app.conf.beat_schedule.update({
    'notifications-resume-campaign-sends': {
        'task': 'apps.notifications.tasks.resume_campaign_sends',
        'schedule': crontab(minute=10),
    },
})

# Daily picks (spec 08 task 3); no-op while the daily_picks switch is off.
app.conf.beat_schedule.update({
    'analytics-build-daily-picks': {
        'task': 'apps.analytics.tasks.build_daily_picks',
        'schedule': crontab(hour=4, minute=15),
    },
})

# Scheduled analytics reports (spec 08 task 4); the task also no-ops while the analytics_console switch is off.
app.conf.beat_schedule.update({
    'analytics-send-due-reports': {
        'task': 'apps.analytics.tasks.send_due_reports',
        'schedule': crontab(minute=15, hour='*/1'),
    },
})

# Scheduled segment refresh (spec 10.4): counts due segments and keeps the membership history.
app.conf.beat_schedule.update({
    'analytics-refresh-due-segments': {
        'task': 'apps.analytics.tasks.refresh_due_segments',
        'schedule': crontab(minute=25),
    },
})

# Win-back: continue approved drafts that stopped early (spec 08 task 5); no-op while the winback switch is off.
app.conf.beat_schedule.update({
    'analytics-resume-winback-sends': {
        'task': 'apps.analytics.tasks.resume_winback_sends',
        'schedule': crontab(minute=40),
    },
})

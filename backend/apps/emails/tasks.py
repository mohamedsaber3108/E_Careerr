"""
Celery tasks for email campaigns and notifications.
"""

from celery import shared_task
from django.contrib.auth import get_user_model
from django.utils import timezone
from datetime import timedelta
import logging

from .models import EmailAccount, EmailLog
from .service import email_service

logger = logging.getLogger(__name__)
User = get_user_model()



def _site() -> str:
    """Public site address for links in emails (F9; same source as PR #9)."""
    from django.conf import settings

    return settings.FRONTEND_URL.rstrip("/")

@shared_task
def send_welcome_email(user_id):
    """
    Send welcome email to a new user.
    
    Args:
        user_id: User ID to send welcome email to
    """
    try:
        user = User.objects.get(id=user_id)
        success, tracking_id = email_service.send_welcome_email(user)
        
        if success:
            logger.info(f"Welcome email sent to {user.email}")
        else:
            logger.error(f"Failed to send welcome email to {user.email}")
        
        return success
    
    except User.DoesNotExist:
        logger.error(f"User {user_id} not found for welcome email")
        return False
    except Exception as e:
        logger.error(f"Error sending welcome email: {e}")
        return False


@shared_task
def send_job_alerts():
    """
    Send job alerts to users with matching preferences.
    Runs hourly to check for new job matches.
    """
    from apps.jobs.visibility import public_visible_jobs
    from apps.profiles.models import UserProfile
    
    logger.info("Starting job alert task")
    
    # Get users with alerts enabled
    profiles = UserProfile.objects.filter(
        email_alerts=True
    ).select_related('user')
    
    if not profiles.exists():
        logger.info("No users with job alerts enabled")
        return
    
    # Get recent jobs (last 24 hours)
    recent_jobs = public_visible_jobs().filter(
        posted_at__gte=timezone.now() - timedelta(hours=24)
    ).select_related('company', 'source')
    
    if not recent_jobs.exists():
        logger.info("No new jobs in last 24 hours")
        return
    
    alerts_sent = 0
    
    for profile in profiles:
        try:
            user = profile.user
            
            # Check if user already received alert recently
            last_alert = EmailLog.objects.filter(
                user=user,
                template__template_type='job_alert'
            ).first()
            
            if last_alert:
                hours_since_last = (timezone.now() - last_alert.sent_at).total_seconds() / 3600
                
                # Respect alert frequency
                frequency = getattr(profile, 'alert_frequency', 'daily')
                if frequency == 'daily' and hours_since_last < 24:
                    continue
                elif frequency == 'weekly' and hours_since_last < 168:
                    continue
            
            # Filter jobs by user preferences
            matching_jobs = []
            # CareerProfile keeps target_locations ([{city, country}]); desired_locations is its list of city names.
            preferred = [str(loc).strip().lower() for loc in profile.desired_locations if loc and str(loc).strip()]
            
            for job in recent_jobs[:50]:  # Limit to 50 jobs per check
                # Check location match
                if preferred:
                    job_location = job.location.lower() if job.location else ''
                    if not any(loc in job_location for loc in preferred):
                        continue
                
                # Check job type match
                if profile.preferred_type and job.employment_type:
                    if job.employment_type not in profile.preferred_type:
                        continue
                
                # Add to matches
                matching_jobs.append({
                    'id': job.id,
                    'title': job.title,
                    'company': job.company.name if job.company else 'Unknown',
                    'location': job.location,
                    'job_type': job.employment_type,
                    'salary_range': f"{job.salary_min or 0} - {job.salary_max or 0} {job.salary_currency}" if job.salary_min or job.salary_max else 'Not specified',
                    # Absolute link to the canonical route /app/jobs/:slug (F9).
                    'url': f"{_site()}/app/jobs/{job.slug}",
                })
            
            # Send alert if matches found
            if matching_jobs:
                success, _ = email_service.send_job_alert(user, matching_jobs[:10])  # Max 10 jobs per alert
                if success:
                    alerts_sent += 1
        
        except Exception as e:
            logger.error(f"Error sending job alert to user {profile.user_id}: {e}")
    
    logger.info(f"Job alerts sent: {alerts_sent}")


@shared_task
def send_weekly_digest():
    """
    Send weekly digest to subscribed users.
    Includes platform stats and personalized recommendations.
    """
    from apps.jobs.visibility import public_visible_jobs
    from apps.profiles.models import UserProfile
    
    logger.info("Starting weekly digest task")
    
    # Get users with weekly digest enabled
    profiles = UserProfile.objects.filter(
        email_alerts=True,
        alert_frequency='weekly'
    ).select_related('user')
    
    if not profiles.exists():
        logger.info("No users with weekly digest enabled")
        return
    
    # Calculate weekly stats
    week_start = timezone.now() - timedelta(days=7)
    
    stats = {
        'week_start': week_start.strftime('%Y-%m-%d'),
        'week_end': timezone.now().strftime('%Y-%m-%d'),
        'new_jobs': public_visible_jobs().filter(posted_at__gte=week_start).count(),
        'total_companies': public_visible_jobs().values('company').distinct().count(),
    }
    
    digests_sent = 0
    
    for profile in profiles:
        try:
            user = profile.user
            
            # Add user-specific stats
            user_stats = stats.copy()
            user_stats['saved_jobs'] = user.saved_jobs.count() if hasattr(user, 'saved_jobs') else 0
            user_stats['applications'] = user.applications.count() if hasattr(user, 'applications') else 0
            
            success, _ = email_service.send_weekly_digest(user, user_stats)
            if success:
                digests_sent += 1
        
        except Exception as e:
            logger.error(f"Error sending weekly digest to user {profile.user_id}: {e}")
    
    logger.info(f"Weekly digests sent: {digests_sent}")


@shared_task
def reset_email_account_counters():
    """
    Reset daily email counters for all accounts.
    Runs at midnight daily.
    """
    logger.info("Resetting email account counters")
    
    accounts = EmailAccount.objects.filter(is_active=True)
    for account in accounts:
        account.today_sent = 0
        account.last_reset = timezone.now().date()
        account.save()
    
    logger.info(f"Reset counters for {accounts.count()} email accounts")


@shared_task
def send_employer_application_notification(application_id):
    """
    Send notification to employer when new application received.
    Also creates a UserNotification record and triggers delivery.

    Args:
        application_id: Application ID
    """
    try:
        from apps.employers.models import JobApplication

        application = JobApplication.objects.select_related('job', 'job__employer_posting__employer').get(id=application_id)

        # Get employer (through JobPosting)
        employer = application.job.employer_posting.employer if hasattr(application.job, 'employer_posting') else None

        if not employer or not employer.user.email:
            logger.warning(f"No employer email for application {application_id}")
            return False

        context = {
            'job_title': application.job.title,
            'applicant_name': application.applicant.get_full_name() if hasattr(application, 'applicant') else 'Applicant',
            'application_date': application.applied_at.strftime('%Y-%m-%d'),
            'application_url': f"/employer/applications/{application.id}/"
        }

        success, _ = email_service.send_template_email(
            user=employer.user,
            template_type='employer_application',
            context_data=context
        )

        # Also create a UserNotification for the employer (notification delivery system)
        from apps.notifications.service import create_and_deliver_notification
        applicant_name = context['applicant_name']
        create_and_deliver_notification(
            user=employer.user,
            notification_type='application_update',
            title=f"New application for {application.job.title}",
            message=f"{applicant_name} applied for {application.job.title} on {context['application_date']}.",
            related_id=str(application.id),
            related_type='application',
            related_url=context['application_url'],
            priority='high',
        )

        return success

    except Exception as e:
        logger.error(f"Error sending employer application notification: {e}")
        return False


@shared_task
def send_dead_url_notification(job_id, url):
    """
    Tell the employer users of a job's company that its apply URL is dead (F10).

    Only for jobs an employer posted (`source_type="employer_posted"`): a
    scraped job has no employer account to tell. Recipients are the
    `EmployerProfile` users of the job's company (the old code imported an
    `Employer` model that does not exist, so it could never send).

    Returns the number of e-mails sent.
    """
    from apps.employers.models import EmployerProfile
    from apps.jobs.models import Job

    try:
        job = Job.objects.get(id=job_id)
    except Job.DoesNotExist:
        logger.warning("dead_url_notification: job %s not found", job_id)
        return 0
    if job.source_type != "employer_posted" or not job.company_id:
        return 0

    context = {
        'job_title': job.title,
        'job_id': job.id,
        'dead_url': url,
        # The edit route needs the employer JobPosting id, not this Job id,
        # so link to the employer dashboard instead (F9).
        'job_edit_url': f"{_site()}/app/employer/dashboard",
    }
    # UX b18: one bilingual mail (Arabic first, RTL; English under it) from
    # files in apps/emails/templates. No language is stored per user, so the
    # mail carries both; no DB template is needed.
    from django.template.loader import render_to_string

    subject = f"رابط التقديم لا يعمل: {job.title} | Apply link not working: {job.title}"
    html = render_to_string("employer_url_dead.html", context)
    text = render_to_string("employer_url_dead.txt", context)
    sent = 0
    # Verified employers only: an admin has not confirmed the others belong
    # to this company.
    profiles = EmployerProfile.objects.filter(
        company_id=job.company_id, is_verified=True
    ).select_related('user')
    for profile in profiles:
        user = profile.user
        if not user or not user.is_active:
            continue
        try:
            success, _ = email_service.send_email(
                to_email=user.email,
                subject=subject,
                html_content=html,
                text_content=text,
                template_type='employer_url_dead',
                user=user,
            )
        except Exception:
            logger.exception("dead_url_notification failed for job %s", job_id)
            continue
        if success:
            sent += 1
        else:
            logger.warning("dead_url_notification not sent to user %s (no mail account free?)", user.pk)
    return sent


@shared_task
def send_re_engagement_emails():
    """
    Send re-engagement emails to inactive users.
    Runs weekly to bring back dormant users.
    """
    from apps.profiles.models import UserProfile
    
    logger.info("Starting re-engagement email task")
    
    # Find users inactive for 30+ days
    inactive_threshold = timezone.now() - timedelta(days=30)
    
    profiles = UserProfile.objects.filter(
        user__last_login__lt=inactive_threshold
    ).select_related('user')
    
    emails_sent = 0
    skipped_not_eligible = 0
    
    for profile in profiles:
        try:
            user = profile.user

            # Re-engagement is a promotional/win-back send, not a
            # transactional notification — gated by the canonical marketing
            # eligibility check (directive item 11). Never sent to a user
            # who hasn't opted into marketing email or who unsubscribed.
            from apps.legal.services import can_send_marketing
            if not can_send_marketing(user, "email"):
                skipped_not_eligible += 1
                continue

            # Check if re-engagement email sent recently
            last_re_engagement = EmailLog.objects.filter(
                user=user,
                template__template_type='re_engagement'
            ).first()
            
            if last_re_engagement and (timezone.now() - last_re_engagement.sent_at).days < 30:
                continue
            
            context = {
                'days_inactive': (timezone.now() - user.last_login).days if user.last_login else 30,
                'login_url': '/login/'
            }
            
            success, _ = email_service.send_template_email(
                user=user,
                template_type='re_engagement',
                context_data=context
            )
            
            if success:
                emails_sent += 1
        
        except Exception as e:
            logger.error(f"Error sending re-engagement email: {e}")
    
    logger.info(f"Re-engagement emails sent: {emails_sent}, skipped (not marketing-eligible): {skipped_not_eligible}")

DEFAULT_CAREER_TIP = "Keep learning and applying to jobs regularly!"


def _practice_visible(user) -> bool:
    """True only while the `education_practice_visible` switch is on for this user. A missing switch means off."""
    from apps.core.flags import is_enabled

    return is_enabled("education_practice_visible", user=user, default=False)


def build_career_digest_context(user, week_start=None, with_ai_tip=True) -> dict:
    """The variables of the weekly career digest for ONE person. The task and the test-send command both use it,
    so a test shows exactly what a real digest would carry. `with_ai_tip=False` skips the model call (the test
    send uses the fixed tip, so a test never spends tokens)."""
    week_start = week_start or timezone.now() - timedelta(days=7)

    # Fetch new matching jobs this week through the one matching interface (decision 0011).
    # This used to import apps.vectors.matching_service, a module that does not exist, so every
    # digest failed with an import error that the except below logged and swallowed.
    from apps.matching.interface import jobs_for_user
    matching_jobs = jobs_for_user(user, since_hours=168, limit=5)

    # Career progress stats
    progress_data = {
        'applications_this_week': user.applications.filter(applied_at__gte=week_start).count() if hasattr(user, 'applications') else 0,
        'interviews_completed': user.interview_sessions.filter(completed_at__gte=week_start).count() if hasattr(user, 'interview_sessions') else 0,
        'profile_completeness': user.career_profile.completeness_score if hasattr(user.career_profile, 'completeness_score') else 50,
    }

    tip = DEFAULT_CAREER_TIP
    if with_ai_tip:
        # AI-generated skill tips
        from apps.intelligence.career_ai import career_ai_service as bedrock_service
        user_skills = [s.skill.name for s in user.career_profile.career_user_skills.all()[:10]] if hasattr(user.career_profile, 'career_user_skills') else []
        tip_prompt = f"Give 1 short career tip (max 2 sentences) for someone with skills: {', '.join(user_skills) or 'entry-level'}."
        try:
            tip_result = bedrock_service.invoke_model(prompt=tip_prompt, max_tokens=100, temperature=0.7, operation="email_tip")
            tip = tip_result if isinstance(tip_result, str) else DEFAULT_CAREER_TIP
        except Exception:
            tip = DEFAULT_CAREER_TIP

    return {
        'user_name': user.get_full_name() or user.email.split('@')[0],
        'matching_jobs': matching_jobs[:5],
        'progress': progress_data,
        'skill_tip': tip,
        'platform_url': _site(),
        # FT-25 step 2: the practice call-to-action shows only while the practice pages are visible.
        'show_practice': _practice_visible(user),
    }


@shared_task
def send_weekly_career_digest():
    """
    F6: Send weekly career digest with matching jobs, progress, tips.
    Runs every Sunday at 9 AM.
    """
    logger.info("Starting weekly career digest task (F6)")

    # Seeded OFF (emails 0006): this digest never sent before, so the first real send waits for the owner.
    from apps.core.flags import is_enabled
    if not is_enabled("weekly_career_digest", default=False):
        logger.info("Weekly career digest skipped: switch weekly_career_digest is off")
        return 0
    
    # Get active job seekers
    users = User.objects.filter(
        role__in=['jobseeker', 'user'],
        is_active=True
    ).select_related('career_profile')
    
    digests_sent = 0
    skipped_not_eligible = 0
    week_start = timezone.now() - timedelta(days=7)
    
    for user in users:
        try:
            # Skip if no career profile
            if not hasattr(user, 'career_profile'):
                continue

            # Unlike send_job_alerts/send_weekly_digest (which only fire for
            # a user who explicitly turned on UserProfile.email_alerts),
            # this digest previously sent to EVERY active job seeker
            # unconditionally — a broad promotional-style blast, not a
            # feature the user opted into. Gated by the canonical marketing
            # eligibility check (directive item 11).
            from apps.legal.services import can_send_marketing
            if not can_send_marketing(user, "email"):
                skipped_not_eligible += 1
                continue

            context = build_career_digest_context(user, week_start)

            success, _ = email_service.send_template_email(
                user=user,
                template_type='weekly_career_digest',
                context_data=context
            )
            
            if success:
                digests_sent += 1
        
        except Exception as e:
            logger.error(f"Error sending career digest to {user.id}: {e}")
    
    logger.info(f"Weekly career digests sent: {digests_sent}, skipped (not marketing-eligible): {skipped_not_eligible}")
    return digests_sent


@shared_task
def send_monthly_career_report():
    """FT-18: email each eligible job seeker their monthly self-development report (Career data only).
    Runs on the 1st of each month at 9 AM. Needs BOTH switches: `monthly_report` (the feature) and
    `monthly_report_email` (this send), seeded OFF. One email per person and month (MonthlyReport.emailed_at)."""
    from apps.analytics import monthly_report
    from apps.core.flags import is_enabled

    if not is_enabled(monthly_report.EMAIL_FLAG, default=False) or not is_enabled(monthly_report.FLAG, default=False):
        logger.info("Monthly career report skipped: a switch is off")
        return 0

    from apps.legal.services import can_send_marketing

    sent = skipped = 0
    for user in User.objects.filter(role__in=['jobseeker', 'user'], is_active=True).iterator():
        try:
            if not monthly_report.enabled(user) or not monthly_report.email_enabled(user):
                continue  # a per-user or per-company override turned it off
            if not monthly_report.entitlement(user)[0] or not can_send_marketing(user, "email"):
                skipped += 1
                continue
            report = monthly_report.get_or_build(user)
            if report is None or report.emailed_at is not None:
                continue
            ok, _ = email_service.send_template_email(
                user=user, template_type='monthly_career_report',
                context_data=monthly_report.email_context(user, report.data))
            if ok:
                report.emailed_at = timezone.now()
                report.save(update_fields=["emailed_at"])
                sent += 1
        except Exception:
            logger.exception("Error sending the monthly career report to user %s", user.pk)
    logger.info("Monthly career reports sent: %s, skipped (not entitled or not marketing-eligible): %s", sent, skipped)
    return sent


@shared_task(time_limit=120, soft_time_limit=100)
def dispatch_center_campaigns():
    """Email Center: start scheduled campaigns that are due, send one rate-limited batch of each running campaign,
    and expire old invitations (apps/emails/center_service.py). Runs every minute: it stops sending after about 50 s
    (BATCH_BUDGET_SECONDS) and the task limit is a hard stop; one run per campaign at a time (cache lock)."""
    from .center_service import dispatch_due

    return dispatch_due()


@shared_task
def purge_import_batches():
    """Email Center: delete pasted or uploaded address lists (ContactImportBatch) older than 30 days."""
    from .center_service import purge_import_batches as purge

    return purge()

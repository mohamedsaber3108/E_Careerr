"""
Job Matching for Email Alerts

This module provides functions to match jobs with user preferences
for email alert generation.
"""

from django.utils import timezone
from datetime import timedelta
import logging

from apps.jobs.models import Job
from apps.jobs.visibility import public_visible_jobs

logger = logging.getLogger(__name__)


def get_matching_jobs_for_user(user, since_hours=24, limit=5):
    """
    Find jobs posted in last N hours that match user's alert criteria.
    
    Args:
        user: User instance with profile preferences
        since_hours: Number of hours to look back for new jobs
        limit: Maximum number of jobs to return
        
    Returns:
        List of matching jobs with match scores (same keys as before, plus `slug`).

    Adapter (decision 0011): the score now comes from the one matching interface, so the alert shows the
    same number as the job page. Jobs with nothing in common (score 0) are still left out.
    """
    from apps.matching.interface import jobs_for_user

    return jobs_for_user(user, since_hours=since_hours, limit=limit, min_score=1)


def get_matching_jobs_for_alert(user, limit=5):
    """
    Get matching jobs for a job alert email.
    
    Args:
        user: User instance
        limit: Maximum number of jobs to return
        
    Returns:
        List of matching jobs with match scores
    """
    return get_matching_jobs_for_user(user, since_hours=24, limit=limit)


def get_weekly_job_summary(user):
    """
    Get a summary of jobs posted this week for weekly digest.
    
    Args:
        user: User instance
        
    Returns:
        Dict with weekly stats and top jobs
    """
    from apps.profiles.models import UserProfile
    
    try:
        profile = UserProfile.objects.get(user=user)
    except UserProfile.DoesNotExist:
        return {'jobs': [], 'stats': {}}
    
    week_start = timezone.now() - timedelta(days=7)
    
    # Get all jobs posted this week
    weekly_jobs = public_visible_jobs().filter(
        posted_at__gte=week_start
    ).select_related('company')
    
    # Get matching jobs for user
    matching_jobs = get_matching_jobs_for_user(user, since_hours=168, limit=10)
    
    stats = {
        'week_start': week_start.strftime('%Y-%m-%d'),
        'total_jobs_this_week': weekly_jobs.count(),
        'matching_jobs': len(matching_jobs),
        'new_companies': weekly_jobs.values('company').distinct().count(),
    }
    
    return {
        'jobs': matching_jobs,
        'stats': stats,
    }
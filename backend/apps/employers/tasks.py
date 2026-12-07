"""Background checks for employer postings."""
import logging

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(ignore_result=True)
def verify_posting_apply_url(posting_id: int) -> None:
    """Verify an external apply URL after the employer saved it. Until this passes the job has no Apply button."""
    from .domain_verification import verify_job_posting_url
    from .models import JobPosting

    posting = JobPosting.objects.select_related("company", "mirrored_job").filter(pk=posting_id).first()
    if posting is None:
        return
    try:
        verify_job_posting_url(posting)
    except Exception:
        logger.exception("verify_posting_apply_url failed for %s", posting_id)


def queue_apply_url_check(posting) -> None:
    """Queue the check. If the broker is down the posting just stays unverified (no Apply button)."""
    try:
        verify_posting_apply_url.delay(posting.pk)
    except Exception:
        logger.warning("apply url check not queued for posting %s", posting.pk, exc_info=True)

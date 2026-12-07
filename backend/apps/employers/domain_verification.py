"""
Domain Verification Service for Employer Job Postings

Ensures apply_url points to the company's legitimate domain,
not aggregators or third-party sites.
"""
import re
import logging
from urllib.parse import urlparse
from typing import Tuple
from django.utils import timezone

from apps.core.safe_fetch import verify_url_is_live, SSRFBlockedError

logger = logging.getLogger(__name__)

# Known aggregators and job boards to block
from apps.verification.models import is_blocked_domain


def extract_domain(url: str) -> str:
    """
    Extract base domain from URL.

    Examples:
        https://careers.acme.com/jobs/123 -> acme.com
        https://www.google.com/apply -> google.com
    """
    parsed = urlparse(url)
    domain = parsed.netloc.lower()

    # Remove www prefix
    if domain.startswith('www.'):
        domain = domain[4:]

    # Extract base domain (e.g., careers.acme.com -> acme.com)
    parts = domain.split('.')
    if len(parts) >= 2:
        return '.'.join(parts[-2:])

    return domain


def normalize_company_name(name: str) -> str:
    """
    Normalize company name for domain matching.

    Examples:
        "Acme Inc." -> "acme"
        "The Tech Company, LLC" -> "techcompany"
    """
    # Remove common suffixes
    name = re.sub(r'\b(inc|llc|ltd|corp|corporation|company|co)\b\.?', '', name, flags=re.IGNORECASE)

    # Remove special chars and whitespace
    name = re.sub(r'[^a-z0-9]', '', name.lower())

    return name


def verify_domain_ownership(company, apply_url: str) -> Tuple[bool, str]:
    """
    Is `apply_url` allowed as this company's direct apply page? (host rules only, no network)

    Same rules as the posting form: not an aggregator, and on the company's own domain or on the company's own
    board at a known ATS. A name that merely looks like the company, or a "careers.*" word in the host, is not enough.
    """
    from .apply_method import MESSAGES, check_external_apply_url

    code = check_external_apply_url(apply_url, company)
    if code is None:
        return True, "Host belongs to the company or its ATS board"
    return False, MESSAGES[code]


def check_url_accessibility(url: str, timeout: int = 5) -> Tuple[bool, str]:
    """
    Check if URL is accessible (returns 200 OK).

    This is an optional check - we don't block on failures since
    companies might have geo-restrictions or auth requirements.
    """
    try:
        is_live, status_code = verify_url_is_live(url, timeout=timeout, allow_http=True)
        if status_code == 200:
            return True, "URL is accessible"
        elif status_code in (301, 302, 307, 308):
            return True, "URL redirects (accessible)"
        elif status_code == 403:
            return True, "URL exists but access restricted (likely geo-fenced)"
        elif status_code:
            return False, f"URL returned status code {status_code}"
        else:
            return False, "Could not access URL"
    except SSRFBlockedError:
        return False, "URL blocked by SSRF protection (private/internal IP)"
    except Exception as e:
        logger.warning(f"URL accessibility check failed for {url}: {e}")
        return False, f"Could not access URL: {str(e)}"


def verify_job_posting_url(job_posting) -> dict:
    """
    Verify an employer posting's external apply URL (run in the background, see tasks.verify_posting_apply_url).

    Passes only when: the host rules hold (company domain or the company's ATS board, not an aggregator), the page
    answers with a 2xx after redirects (SSRF-safe GET, never a POST), the final host still passes the host rules and
    is not an aggregator, and the page does not say the vacancy is closed. A quick-apply posting has no URL to check.
    """
    from apps.core.safe_fetch import safe_fetch
    from apps.verification.stages.ats_fingerprint import ATSFingerprintStage
    from apps.verification.stages.posting_presence import PostingPresenceStage

    from .apply_method import check_external_apply_url, MESSAGES, method_of, QUICK

    apply_url = job_posting.apply_url
    company = job_posting.company
    is_valid, is_accessible, reason, note = False, False, "", ""
    final_url = apply_url

    if method_of(apply_url) == QUICK:
        reason = "Quick apply on E-Career: no external URL to verify"
    else:
        code = check_external_apply_url(apply_url, company)
        if code:
            reason = MESSAGES[code]
        else:
            try:
                page = safe_fetch(apply_url, method="GET", timeout=10, allow_http=True, read_body=True)
            except SSRFBlockedError:
                page = None
                reason = "The address is blocked by SSRF protection (private or internal network)"
            except Exception as e:  # network error, DNS failure, timeout
                page = None
                reason = "Could not reach the apply page"
                logger.warning("posting apply url fetch failed %s: %s", job_posting.pk, type(e).__name__)
            if page is not None:
                final_url = page.final_url or apply_url
                status_ok = 200 <= int(page.status_code or 0) < 300
                is_accessible = status_ok
                if not status_ok:
                    reason = f"The apply page answered with status {page.status_code or 'no response'}"
                elif ATSFingerprintStage().is_blocked(final_url) or check_external_apply_url(final_url, company):
                    reason = "The apply page redirects away from your company's domain"
                elif PostingPresenceStage().assess(page, job_posting.title).state == "closed":
                    reason = "The apply page says the vacancy is closed"
                else:
                    is_valid, reason = True, "Verified: company host, page reachable, vacancy shown"
                note = f"final_host={host_for_log(final_url)} status={page.status_code}"

    job_posting.apply_url_verified = is_valid
    job_posting.apply_url_checked_at = timezone.now()
    job_posting.save(update_fields=['apply_url_verified', 'apply_url_checked_at'])
    _sync_mirrored_job(job_posting, is_valid)

    result = {
        'is_valid': is_valid,
        'is_accessible': is_accessible,
        'reason': reason,
        'accessibility_note': note,
        'requires_manual_review': False,
    }
    logger.info("Apply URL verification for JobPosting %s: valid=%s reason=%s", job_posting.id, is_valid, reason)
    return result


def host_for_log(url: str) -> str:
    try:
        return urlparse(url).hostname or ""
    except ValueError:
        return ""


def _sync_mirrored_job(job_posting, is_valid: bool) -> None:
    """Keep the published Job in step: its Apply button follows apply_url_verified (Job.can_apply_direct)."""
    job = job_posting.mirrored_job
    if job is None or not job_posting.apply_url:
        return
    job.apply_url_verified = is_valid
    job.apply_url_checked_at = job_posting.apply_url_checked_at
    fields = ['apply_url_verified', 'apply_url_checked_at']
    if job.quality_state in ('direct_verified', 'needs_verification'):
        job.quality_state = 'direct_verified' if is_valid else 'needs_verification'
        fields.append('quality_state')
    job.save(update_fields=fields)


def bulk_verify_unverified_postings(limit: int = 100) -> dict:
    """
    Batch verify all unverified job postings.

    Used for admin bulk operations or scheduled tasks.
    """
    from .models import JobPosting

    unverified = JobPosting.objects.filter(
        apply_url_verified=False,
        apply_url_checked_at__isnull=True
    )[:limit]

    results = {
        'total': unverified.count(),
        'verified': 0,
        'failed': 0,
        'manual_review': 0,
    }

    for posting in unverified:
        result = verify_job_posting_url(posting)

        if result['is_valid']:
            results['verified'] += 1
        elif result['requires_manual_review']:
            results['manual_review'] += 1
        else:
            results['failed'] += 1

    logger.info(f"Bulk verification complete: {results}")

    return results

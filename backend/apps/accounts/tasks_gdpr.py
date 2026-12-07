"""
GDPR Compliance Celery Tasks
"""
import json
import logging
from datetime import timedelta
from django.utils import timezone
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task
def generate_data_export(request_id):
    """
    Generate GDPR data export for user.

    Collects all user data from across the platform and packages as JSON.
    """
    from .models_gdpr import DataExportRequest
    from django.contrib.auth import get_user_model

    User = get_user_model()

    try:
        export_request = DataExportRequest.objects.get(id=request_id)
        export_request.status = 'processing'
        export_request.save()

        user = export_request.user

        # Everything stored about the user, and only theirs: one registry shared with the erasure
        # (apps/accounts/gdpr_data.py), so export and deletion cover the same set.
        from .gdpr_data import collect_user_data

        collected = collect_user_data(user)
        data = {
            'export_date': timezone.now().isoformat(),
            'user_id': str(user.id),
            'account': collected['account'],
            'categories': collected['categories'],
        }

        # Convert to JSON
        json_content = json.dumps(data, indent=2, ensure_ascii=False)

        # Save to file
        filename = f"data_export_{user.id}_{timezone.now().strftime('%Y%m%d_%H%M%S')}.json"
        file_path = f"gdpr_exports/{filename}"

        # Save using Django storage (works with S3 or local)
        saved_path = default_storage.save(file_path, ContentFile(json_content.encode('utf-8')))

        # Update request
        export_request.status = 'completed'
        export_request.file_path = saved_path
        export_request.file_size_bytes = len(json_content.encode('utf-8'))
        export_request.completed_at = timezone.now()
        export_request.expires_at = timezone.now() + timedelta(days=30)
        export_request.save()

        logger.info(f"Data export completed for user {user.id}: {saved_path}")

    except Exception as e:
        logger.error(f"Data export failed for request {request_id}: {e}")
        try:
            export_request.status = 'failed'
            export_request.error_message = str(e)
            export_request.save()
        except Exception:
            logger.warning("could not mark data export request as failed", exc_info=True)


@shared_task
def process_account_deletion(deletion_request_id):
    """
    Anonymize user data after 30-day grace period.

    GDPR requires PII to be removed, but we keep anonymized records
    for analytics (e.g., application counts, but not identifiable info).
    """
    from .models_gdpr import AccountDeletionRequest
    from django.contrib.auth import get_user_model
    from apps.legal.models import LegalHold

    User = get_user_model()

    try:
        deletion_request = AccountDeletionRequest.objects.get(id=deletion_request_id)

        if deletion_request.status != 'pending':
            logger.warning(f"Deletion request {deletion_request_id} not pending, skipping")
            return

        # Defense in depth (directive item 9): re-check the legal hold at
        # the actual executor, not just at the scheduler that dispatched
        # this task — a hold placed AFTER dispatch but before this task
        # runs must still block execution.
        if LegalHold.objects.filter(user=deletion_request.user, released_at__isnull=True).exists():
            logger.warning(
                f"Account deletion blocked by active legal hold for user {deletion_request.user_id}, "
                f"deletion request {deletion_request_id} left pending."
            )
            return

        deletion_request.status = 'processing'
        deletion_request.save()

        # Delete or anonymise personal data in every app, then the account row itself
        # (apps/accounts/gdpr_data.py). If any category fails the request is marked failed and can be re-run.
        from .gdpr_data import erase_user_data

        user = deletion_request.user
        erase_user_data(user)

        # Mark deletion complete
        deletion_request.status = 'completed'
        deletion_request.reason = ''
        deletion_request.ip_address = None
        deletion_request.error_message = ''
        deletion_request.completed_at = timezone.now()
        deletion_request.save()

        logger.info(f"Account deletion completed for user {user.id}")

    except Exception as e:
        logger.error(f"Account deletion failed for request {deletion_request_id}: {e}")
        try:
            deletion_request.status = 'failed'
            deletion_request.error_message = str(e)
            deletion_request.save()
        except Exception:
            logger.warning("could not mark account deletion request as failed", exc_info=True)


@shared_task
def execute_due_account_deletions():
    """Scheduled sweep (Celery Beat) that finds AccountDeletionRequest rows
    whose 30-day grace period has elapsed and actually executes them.

    Directive-mandated gap fix (item 8): this task did not exist before —
    `AccountDeletionRequest` rows were created with a `scheduled_for` date
    but nothing ever checked that date and triggered `process_account_
    deletion`. This is that missing scheduler.

    Directive-mandated safety (item 9): a user under an active
    `apps.legal.LegalHold` is NEVER deleted, no exceptions — checked here
    before dispatching the real deletion task, not just at some innner
    layer that might get bypassed.
    """
    from .models_gdpr import AccountDeletionRequest
    from apps.legal.models import LegalHold

    held_user_ids = set(
        LegalHold.objects.filter(released_at__isnull=True, user__isnull=False)
        .values_list("user_id", flat=True)
    )

    due = AccountDeletionRequest.objects.filter(
        status="pending", scheduled_for__lte=timezone.now(),
    )

    dispatched = 0
    skipped_held = 0
    for deletion_request in due:
        if deletion_request.user_id in held_user_ids:
            skipped_held += 1
            logger.warning(
                "account_deletion_skipped_legal_hold",
                extra={"deletion_request_id": deletion_request.id, "user_id": deletion_request.user_id},
            )
            continue
        process_account_deletion.delay(str(deletion_request.id))
        dispatched += 1

    logger.info(
        f"execute_due_account_deletions: dispatched={dispatched} skipped_held={skipped_held} "
        f"total_due={due.count()}"
    )
    return {"dispatched": dispatched, "skipped_held": skipped_held}


@shared_task
def cleanup_expired_exports():
    """
    Delete expired data export files (runs daily via Celery Beat).

    GDPR exports are kept for 30 days, then automatically deleted.
    """
    from .models_gdpr import DataExportRequest

    now = timezone.now()
    expired = DataExportRequest.objects.filter(
        status='completed',
        expires_at__lte=now
    )

    deleted_count = 0
    for export_request in expired:
        try:
            # Delete file
            if export_request.file_path and default_storage.exists(export_request.file_path):
                default_storage.delete(export_request.file_path)

            # Mark as expired
            export_request.status = 'expired'
            export_request.file_path = ''
            export_request.save()

            deleted_count += 1
        except Exception as e:
            logger.error(f"Failed to delete expired export {export_request.id}: {e}")

    logger.info(f"Cleaned up {deleted_count} expired data exports")


@shared_task
def enforce_data_retention():
    """Daily retention sweep (Celery Beat). Old contact messages are always purged. Everything else runs only when
    the `data_retention` switch is ON (default OFF).

    With the switch on, removes old data exports, ApplyClick rows and EventLog rows (periods in apps/accounts/retention.py and
    docs/go-live/RETENTION.md). Users under an active legal hold are skipped.
    """
    from apps.core.flags import is_enabled

    from . import retention

    if not is_enabled(retention.FLAG, default=False):
        # The switch governs everything else. Contact messages are purged regardless (CONTACT_RETENTION_DAYS).
        return {"enabled": False, "contact_messages": retention.enforce_contact_only()}
    result = retention.enforce()
    logger.info("enforce_data_retention: %s", result)
    return {"enabled": True, **result}

from celery import shared_task
from apps.core.task_locks import single_instance


@shared_task
@single_instance("analytics.send_due_reports", ttl=3600)
def send_due_reports() -> int:
    """Deliver scheduled saved reports (spec 08 task 4). Does nothing while analytics_console is off."""
    from apps.core.flags import is_enabled

    if not is_enabled("analytics_console", default=False):
        return 0
    from apps.analytics import reports

    return reports.run_due()


@shared_task(bind=True, max_retries=24)  # a held lock is retried every 10 minutes for 4 hours (the lock TTL)
@single_instance("analytics.send_winback", ttl=4 * 3600, key=lambda self, draft_id, *a, **k: draft_id, retry_in=600)
def send_winback(self, draft_id: int) -> dict:
    """Send an approved win-back draft (spec 08 task 5). Does nothing while the winback switch is off."""
    from apps.analytics import winback

    return winback.send_draft(draft_id)


@shared_task
@single_instance("analytics.resume_winback", ttl=1800)
def resume_winback_sends() -> int:
    """Hourly: continue approved drafts that stopped early (for example no mail account had room)."""
    from apps.analytics.models import WinbackDraft
    from apps.core.flags import is_enabled

    if not is_enabled("winback", default=False):
        return 0
    ids = list(WinbackDraft.objects.filter(status="approved").values_list("pk", flat=True))
    for pk in ids:
        send_winback.delay(pk)
    return len(ids)


@shared_task
@single_instance("analytics.refresh_segments", ttl=3600)
def refresh_due_segments() -> int:
    """Hourly: count every scheduled segment that is due and keep the membership history (spec 10.4)."""
    from apps.analytics import segments

    return segments.refresh_due()


@shared_task
@single_instance("analytics.daily_picks", ttl=3600)
def build_daily_picks() -> int:
    """Build today's picks for entitled users (spec 08 task 3). No-op while the daily_picks switch is off."""
    from apps.analytics import daily_picks

    return daily_picks.run_daily()

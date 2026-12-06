from celery import shared_task


@shared_task
def send_due_reports() -> int:
    """Deliver scheduled saved reports (spec 08 task 4). Does nothing while analytics_console is off."""
    from apps.core.flags import is_enabled

    if not is_enabled("analytics_console", default=False):
        return 0
    from apps.analytics import reports

    return reports.run_due()


@shared_task
def send_winback(draft_id: int) -> dict:
    """Send an approved win-back draft (spec 08 task 5). Does nothing while the winback switch is off."""
    from apps.analytics import winback

    return winback.send_draft(draft_id)


@shared_task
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
def build_daily_picks() -> int:
    """Build today's picks for entitled users (spec 08 task 3). No-op while the daily_picks switch is off."""
    from apps.analytics import daily_picks

    return daily_picks.run_daily()

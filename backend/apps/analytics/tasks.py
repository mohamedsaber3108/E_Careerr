from celery import shared_task


@shared_task
def send_due_reports() -> int:
    """Deliver scheduled saved reports (spec 08 task 4). Does nothing while analytics_console is off."""
    from apps.core.flags import is_enabled

    if not is_enabled("analytics_console", default=False):
        return 0
    from apps.analytics import reports

    return reports.run_due()

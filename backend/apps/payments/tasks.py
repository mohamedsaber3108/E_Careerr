"""Spec 07 task 7: scheduled jobs for promotions."""
from celery import shared_task


@shared_task(name="apps.payments.tasks.expire_trials")
def expire_trials() -> int:
    """Mark trials past their end as expired. Customers are already back on their old plan by then."""
    from . import promotions

    return promotions.expire_trials()

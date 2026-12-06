"""Spec 07 task 7: scheduled jobs for promotions."""
from celery import shared_task
from apps.core.task_locks import single_instance


@shared_task(name="apps.payments.tasks.expire_trials")
@single_instance("payments.expire_trials", ttl=1800)
def expire_trials() -> int:
    """Mark trials past their end as expired. Customers are already back on their old plan by then."""
    from . import promotions

    return promotions.expire_trials()

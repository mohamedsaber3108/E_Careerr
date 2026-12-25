from django.apps import AppConfig


class PaymentsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.payments"
    verbose_name = "Payments & Financial Core"

    def ready(self):
        from . import admin_pricing  # noqa: F401  (registers the price and mass-grant approval actions)
        from . import plan_changes  # noqa: F401  (registers the plan publish approval action)
        from . import student_evidence  # noqa: F401  (registers the daily evidence purge task)
        from . import price_schedule  # noqa: F401  (registers the task that switches on scheduled prices)
        from . import invoices  # noqa: F401  (fixes the VAT terms of each new order)
        from . import catalogue_cache

        catalogue_cache.connect()  # a change to anything the public catalogue shows clears its cache

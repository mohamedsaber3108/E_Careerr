from django.apps import AppConfig


class PaymentsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.payments"
    verbose_name = "Payments & Financial Core"

    def ready(self):
        from . import admin_pricing  # noqa: F401  (registers the price and mass-grant approval actions)
        from . import invoices  # noqa: F401  (fixes the VAT terms of each new order)

from django.apps import AppConfig


class AnalyticsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.analytics"
    verbose_name = "Analytics"

    def ready(self):
        # Win-back sends wait in the approvals queue (spec 08 task 5).
        from apps.analytics import winback

        winback.register()
        from apps.analytics import signals

        signals.connect()

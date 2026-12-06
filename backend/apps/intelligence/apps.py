from django.apps import AppConfig


class IntelligenceConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.intelligence"
    verbose_name = "AI Intelligence"

    def ready(self):
        # Registers the admin agent's approval actions so the approvals queue can run them.
        from apps.intelligence import admin_agent  # noqa: F401

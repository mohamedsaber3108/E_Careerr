from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.core"
    verbose_name = "Core"

    def ready(self):
        # A-01: the Django admin site asks the permission catalogue, so a
        # user with is_staff but no admin role cannot open it. This covers
        # the default `admin.site` only (the one config/urls.py mounts); a
        # second AdminSite would need the same gate.
        from django.contrib import admin
        from apps.core.rbac import admin_site_has_permission
        admin.site.has_permission = admin_site_has_permission
        # After the password, staff with a device enter a code on the admin sign-in page (accounts/mfa.py).
        from apps.accounts.mfa import wrap_admin_login

        admin.site.login = wrap_admin_login(admin.site.login)

        from apps.core import startup_checks  # noqa: F401  (registers the SECRET_KEY strength system check)

        # Go-live rule 4: refuse to start with a test double switched on while DEBUG is off.
        from apps.core.startup_checks import assert_no_mock_providers_in_production

        assert_no_mock_providers_in_production()

        # SEC-20: the dev settings module must never run with DEBUG off.
        from apps.core.startup_checks import assert_dev_settings_not_in_production

        assert_dev_settings_not_in_production()

        # Spec 09 task 2: error tracking, active only when SENTRY_DSN is set (web and Celery both run ready()).
        from apps.core.error_tracking import init_error_tracking

        init_error_tracking()

        # Spec 01 task 4: registers the cache-clearing signals for feature flags.
        from apps.core import flags  # noqa: F401
        from apps.core import exports  # noqa: F401  (registers the large-export approval action)
        from apps.core import ai_drafts  # noqa: F401  (registers the AI draft approval actions)
        from apps.core import admin_sensitive  # noqa: F401  (registers the spec 6.4 two-person approval actions)

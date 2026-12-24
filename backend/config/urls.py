"""
Root URL configuration for USAM Career Compass backend.
"""
from django.contrib import admin
from django.urls import path, re_path, include
from django.conf import settings
from django.conf.urls.static import static
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView, SpectacularRedocView
from apps.core.permissions import StaffDocsAccess
from apps.core.views import HealthCheckView, DetailedHealthCheckView
from apps.core.readiness import ReadinessView
from apps.jobs.public_stats import PublicStatsView
from apps.core import seo, seo_head

from django.views.generic import RedirectView
from apps.core.admin_upgrade import upgrade_admin_site

# Owner order: the Django admin at /admin/ is the only admin. Every model gets the Unfold look, role checks,
# read-only finance records, hidden secrets, export and an audit row (apps/core/admin_upgrade.py).
upgrade_admin_site(admin.site)

urlpatterns = [
    # The old React console moved into the Django admin: every /admin/console link lands on /admin/.
    path("admin/console", RedirectView.as_view(url="/admin/", permanent=False, query_string=False)),
    path("admin/console/", RedirectView.as_view(url="/admin/", permanent=False, query_string=False)),
    path("admin/console/<path:rest>", RedirectView.as_view(url="/admin/", permanent=False, query_string=False)),
    # Admin language switch (English / Arabic); nginx already sends /admin/ to Django.
    path("admin/i18n/", include("django.conf.urls.i18n")),
    # One admin URL only.
    path("admin/", admin.site.urls),

    # Health check
    path("health/", HealthCheckView.as_view(), name="health-check"),
    path("health/detailed/", DetailedHealthCheckView.as_view(), name="health-check-detailed"),
    path("health/ready/", ReadinessView.as_view(), name="health-ready"),

    # API v1
    path("api/v1/", include([
        path("auth/", include("apps.accounts.urls")),
        path("users/", include("apps.users.urls")),
        path("jobs/", include("apps.jobs.urls")),
        path("public/stats/", PublicStatsView.as_view(), name="public-stats"),
        path("profile/", include("apps.profiles.urls")),
        path("analytics/", include("apps.analytics.urls")),
        path("ads/", include("apps.ads.urls")),
        path("admin-api/", include("apps.core.admin_urls")),
        # Rashid AI Assistant (Phase 2B)
        path("rashid/", include("apps.rashid.urls")),
        # Employer Portal (Phase 3A)
        path("employer/", include("apps.employers.urls")),
        # Search (Phase 1)
        path("search/", include("apps.search.urls")),
        # Vector Search (Phase 1 Week 6)
        path("vectors/", include("apps.vectors.urls")),
         # Career Intelligence (Phase 2)
         path("career/", include("apps.career.urls")),
         # Skills Taxonomy (Phase 2)
         path("skills/", include("apps.skills.urls")),
         # Salary Intelligence (Phase 3)
         path("salary/", include("apps.salary.urls")),
          # Assessment Platform (Phase 3)
          path("assessment/", include("apps.assessment.urls")),
          # Interviews App (Phase 4)
          path("interviews/", include("apps.interviews.urls")),
          # Resume Builder (Phase 5)
          path("resume/", include("apps.resume.urls")),
          # Notification Preferences (Phase 5)
          path("notifications/", include("apps.notifications.urls")),
           # Monitoring (Phase 3)
          path("monitoring/", include("apps.monitoring.urls")),
         # Core (Rule Engine, Feature Flags, GitHub) - Week 13
         path("core/", include("apps.core.urls")),
         # Intelligence Layer (Phase 6 - Unified AI)
         path("intelligence/", include("apps.intelligence.urls")),
         # Financial core — payments, checkout, webhooks
         path("payments/", include("apps.payments.urls")),
         # Legal, Privacy, Consent & Admin Legal Control Plane
         path("legal/", include("apps.legal.urls")),
     ])),

    # Email tracking (Phase 2D)
    path("emails/", include("apps.emails.urls")),

    # API Documentation
    # Staff only unless DEBUG (StaffDocsAccess). Send the access token in the Authorization header.
    path("api/schema/", SpectacularAPIView.as_view(permission_classes=[StaffDocsAccess]), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema", permission_classes=[StaffDocsAccess]), name="swagger-ui"),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema", permission_classes=[StaffDocsAccess]), name="redoc"),

    # django-allauth (for social auth callbacks)
    path("accounts/", include("allauth.urls")),

    # SEO: robots and a cached sitemap of public pages plus visible jobs (apps/core/seo.py).
    # The old django.contrib.sitemaps route raised on reverse('home'), so it is replaced.
    path("robots.txt", seo.robots_txt, name="robots-txt"),
    path("sitemap.xml", seo.sitemap_xml, name="sitemap-xml"),
    # Public job and company pages: the built SPA index.html with the page's own head (apps/core/seo_head.py).
    # nginx sends exactly these two paths here (deploy/nginx/usam-seo.conf).
    re_path(r"^jobs/(?P<slug>[^/]+)/?$", seo_head.job_page, name="seo-job-page"),
    re_path(r"^companies/(?P<slug>[^/]+)/?$", seo_head.company_page, name="seo-company-page"),
]

# JSON for /api/, a plain page elsewhere; neither shows a stack trace.
handler404 = "apps.core.seo.not_found"
handler500 = "apps.core.seo.server_error"

# Serve media files in development
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
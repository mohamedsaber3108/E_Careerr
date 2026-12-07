"""
Sitemap configuration for job listings.
Generates sitemap.xml for search engine optimization.
"""
from django.contrib.sitemaps import Sitemap
from apps.jobs.models import Company
from apps.jobs.visibility import public_visible_jobs


def sitemap_jobs():
    """Jobs listed in a sitemap: visible, not expired, with a verified employer link (one rule for
    JobSitemap and apps.core.seo). quality_state is authoritative for visibility, not the legacy status."""
    return (
        public_visible_jobs()
        .filter(apply_url_verified=True)
        .exclude(direct_apply_url__isnull=True)
        .exclude(direct_apply_url="")
    )


class StaticPagesSitemap(Sitemap):
    """Sitemap for static pages."""
    
    changefreq = "weekly"
    priority = 0.8
    protocol = "https"
    
    # Public SPA pages (frontend/src/App.tsx). The old items were Django URL names that do not exist.
    PATHS = ["/", "/jobs", "/features", "/for-individuals", "/for-businesses", "/pricing", "/about", "/contact", "/legal"]

    def items(self):
        return self.PATHS

    def location(self, item):
        return item


class JobSitemap(Sitemap):
    """Sitemap for job listings."""
    
    changefreq = "daily"
    priority = 0.9
    protocol = "https"
    
    def items(self):
        # Only jobs a visitor can actually apply to through a verified employer link (sitemap_jobs).
        return sitemap_jobs()
    
    def lastmod(self, obj):
        return obj.updated_at if hasattr(obj, 'updated_at') else obj.created_at
    
    def location(self, obj):
        # SPA path, not the API URL (/api/v1/jobs/<slug>/).
        return f"/jobs/{obj.slug}"


class CompanySitemap(Sitemap):
    """Sitemap for company profiles."""
    
    changefreq = "monthly"
    priority = 0.7
    protocol = "https"
    
    def items(self):
        return Company.objects.filter(is_active=True)
    
    def lastmod(self, obj):
        return obj.updated_at if hasattr(obj, 'updated_at') else obj.created_at
    
    def location(self, obj):
        return f"/companies/{obj.slug}"


# Export all sitemaps
sitemaps = {
    'static': StaticPagesSitemap,
    'jobs': JobSitemap,
    'companies': CompanySitemap,
}
"""robots.txt and sitemap.xml, plus JSON error handlers for /api/ (AUDIT.md section 13)."""
from urllib.parse import quote

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_GET

SITEMAP_CACHE_KEY = "seo:sitemap:v1"
SITEMAP_TTL = 60 * 60  # one hour

# Public SPA pages (see frontend/src/App.tsx): no sign-in needed.
PUBLIC_PAGES = ["/", "/jobs", "/features", "/for-individuals", "/for-businesses", "/about", "/contact", "/pricing", "/legal"]
MAX_JOB_URLS = 5000
MAX_COMPANY_URLS = 5000


def _base() -> str:
    return str(getattr(settings, "FRONTEND_URL", "") or "").rstrip("/")


@require_GET
def robots_txt(request):
    admin = "/" + str(getattr(settings, "ADMIN_URL", "admin/")).lstrip("/")
    lines = [
        "User-agent: *",
        "Allow: /",
        "Disallow: /api/",
        "Disallow: /admin-api/",
        f"Disallow: {admin}",
        "Disallow: /app/",
        "Disallow: /accounts/",
        "Disallow: /ws/",
        "",
    ]
    base = _base()
    if base:
        lines.append(f"Sitemap: {base}/sitemap.xml")
    resp = HttpResponse("\n".join(lines) + "\n", content_type="text/plain; charset=utf-8")
    resp["Cache-Control"] = "public, max-age=3600"
    return resp


def _build_sitemap() -> str:
    from xml.sax.saxutils import escape

    from apps.core import flags
    from apps.jobs.sitemaps import sitemap_jobs

    base = _base()
    urls = [f"{base}{p}" for p in PUBLIC_PAGES]
    jobs = sitemap_jobs().order_by("-updated_at").values_list("slug", flat=True)
    urls += [f"{base}/jobs/{quote(slug, safe='')}" for slug in jobs[:MAX_JOB_URLS] if slug]
    # Public company pages (same rule as the page itself: active, not merged), when the directory is on.
    if flags.is_enabled("companies_directory", default=True):
        from apps.core.seo_head import public_company_qs

        slugs = public_company_qs().order_by("-updated_at").values_list("slug", flat=True)
        urls += [f"{base}/companies/{quote(slug, safe='')}" for slug in slugs[:MAX_COMPANY_URLS] if slug]
    body = "".join(f"<url><loc>{escape(u)}</loc></url>" for u in urls)
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + body + "</urlset>")


@require_GET
def sitemap_xml(request):
    xml = cache.get(SITEMAP_CACHE_KEY)
    if xml is None:
        xml = _build_sitemap()
        cache.set(SITEMAP_CACHE_KEY, xml, SITEMAP_TTL)
    resp = HttpResponse(xml, content_type="application/xml; charset=utf-8")
    resp["Cache-Control"] = "public, max-age=3600"
    return resp


def _wants_json(request) -> bool:
    return request.path.startswith("/api/") or request.path.startswith("/health")


def not_found(request, exception=None):
    if _wants_json(request):
        return JsonResponse({"success": False, "data": None, "message": "Not found.", "errors": ["not_found"]},
                            status=404)
    return HttpResponse("<!doctype html><title>Not found</title><h1>Not found</h1>", status=404)


def server_error(request):
    if _wants_json(request):
        return JsonResponse({"success": False, "data": None, "message": "Something went wrong.",
                             "errors": ["server_error"]}, status=500)
    return HttpResponse("<!doctype html><title>Error</title><h1>Something went wrong</h1>", status=500)

"""Server-side head for the public job and company pages (gap G3).

The SPA (frontend/dist/index.html) sets its canonical, Open Graph tags and JSON-LD with JavaScript. Link previews and
simple crawlers do not run JavaScript, so nginx sends exactly /jobs/<slug> and /companies/<slug> here (see
deploy/nginx/usam-seo.conf). The view returns the same built index.html with the page's own title, description,
canonical, Open Graph tags and, for open jobs only, the JobPosting JSON-LD put into <head>. The SPA boots the same.

The rules mirror frontend/src/lib/job-seo.ts, public-seo.ts and hooks/use-job-seo.ts:
- JobPosting only when the job has a verified employer apply link and is not expired (expired: no JobPosting).
- Organization JSON-LD only for admin-verified companies.
- No job-board address in the markup; a company website that is a job board is left out.
- Every value is escaped for HTML, and JSON-LD is written with < > & as \\u escapes so it cannot close the script tag.
"""
import json
import logging
import os
import re
import uuid
from html import escape
from urllib.parse import quote, urlparse

from django.conf import settings
from django.http import HttpResponse
from django.utils import timezone
from django.utils.html import strip_tags
from django.views.decorators.http import require_GET

logger = logging.getLogger(__name__)

SITE_NAME = "USAM Jobs"
DEFAULT_DIST_INDEX = "/var/www/usam/frontend/dist/index.html"

# Same list as frontend/src/lib/job-seo.ts AGGREGATOR_HOSTS.
AGGREGATOR_HOSTS = (
    "linkedin.com", "bayt.com", "wuzzuf.net", "gulftalent.com", "indeed.com", "glassdoor.com", "naukrigulf.com",
    "monster.com", "ziprecruiter.com", "jooble.org", "adzuna.com", "careerjet.com", "talent.com", "simplyhired.com",
)
EMPLOYMENT_TYPES = {
    "full_time": "FULL_TIME", "part_time": "PART_TIME", "contract": "CONTRACTOR",
    "internship": "INTERN", "freelance": "CONTRACTOR",
}
JOINERS = {"en": "at", "ar": "في"}

_index_cache = {"path": None, "mtime": None, "html": None}


def _origin() -> str:
    return str(getattr(settings, "FRONTEND_URL", "") or "").rstrip("/")


def is_aggregator_url(url) -> bool:
    if not url:
        return False
    try:
        host = (urlparse(str(url)).hostname or "").lower()
    except ValueError:
        return False
    return any(host == h or host.endswith("." + h) for h in AGGREGATOR_HOSTS)


def _lang(request) -> str:
    return "ar" if request.GET.get("lang") == "ar" else "en"


def _attr(value) -> str:
    return escape(str(value), quote=True)


def meta_description(title, company_name, location, description, lang="en") -> str:
    """Plain text of at most 155 characters (same shape as metaDescription in job-seo.ts)."""
    at = JOINERS[lang]
    head = " ".join(x for x in (title, company_name and f"{at} {company_name}", location and f"{at} {location}") if x)
    body = re.sub(r"\s+", " ", strip_tags(description or "")).strip()
    text = f"{head}. {body}" if body else head
    return text[:152].rstrip() + "..." if len(text) > 155 else text


def json_ld_script(data: dict) -> str:
    """A JSON-LD script tag that cannot be closed early by the data (< > & and line separators escaped)."""
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    for ch, rep in (("<", "\\u003c"), (">", "\\u003e"), ("&", "\\u0026"), ("\u2028", "\\u2028"), ("\u2029", "\\u2029")):
        raw = raw.replace(ch, rep)
    return f'<script type="application/ld+json" id="server-jsonld">{raw}</script>'


def job_is_open(job) -> bool:
    """JobPosting rule of use-job-seo.ts: verified employer apply link, not marked expired, deadline not passed."""
    if not (job.apply_url_verified and job.direct_apply_url):
        return False
    if job.is_expired:
        return False
    return not (job.deadline is not None and job.deadline < timezone.localdate())


def job_posting_json_ld(job, origin: str) -> dict:
    """schema.org JobPosting (buildJobPostingJsonLd in job-seo.ts). Keys without data are left out."""
    company = job.company
    org = {"@type": "Organization", "name": company.name}
    if company.website and not is_aggregator_url(company.website):
        org["sameAs"] = company.website
    out = {
        "@context": "https://schema.org",
        "@type": "JobPosting",
        "title": job.title,
        "description": (job.description or "")[:5000],
        "datePosted": job.posted_at.isoformat() if job.posted_at and job.posted_at_is_known else None,
        "validThrough": job.deadline.isoformat() if job.deadline else None,
        "hiringOrganization": org,
        "url": f"{origin}/jobs/{quote(job.slug, safe='')}",
        "directApply": bool(job.can_apply_direct),
    }
    if job.location:
        out["jobLocation"] = {"@type": "Place", "address": {"@type": "PostalAddress", "addressLocality": job.location}}
    if job.location_type == "remote" or job.work_arrangement == "remote":
        out["jobLocationType"] = "TELECOMMUTE"
    employment = EMPLOYMENT_TYPES.get(job.employment_type or "")
    if employment:
        out["employmentType"] = employment
    if (job.salary_min or job.salary_max) and job.salary_currency:
        value = {"@type": "QuantitativeValue"}
        if job.salary_min:
            value["minValue"] = job.salary_min
        if job.salary_max:
            value["maxValue"] = job.salary_max
        out["baseSalary"] = {"@type": "MonetaryAmount", "currency": job.salary_currency, "value": value}
    return {k: v for k, v in out.items() if v is not None}


def organization_json_ld(company, origin: str):
    """schema.org Organization for admin-verified companies only (buildOrganizationJsonLd in job-seo.ts)."""
    if company.is_verified is not True:
        return None
    out = {"@context": "https://schema.org", "@type": "Organization", "name": company.name,
           "url": f"{origin}/companies/{quote(company.slug, safe='')}"}
    if company.logo_url:
        out["logo"] = company.logo_url
    if company.snippet:
        out["description"] = company.snippet
    if company.website and not is_aggregator_url(company.website):
        out["sameAs"] = company.website
    return out


def head_html(*, title, description, url, lang, json_ld=None) -> str:
    """The tags injected into <head>. Everything is escaped here, once."""
    og_title = f"{title} | {SITE_NAME}"
    parts = [
        f"<title>{escape(og_title)}</title>",
        f'<meta name="description" content="{_attr(description)}" />',
        f'<link rel="canonical" href="{_attr(url)}" />',
        f'<link rel="alternate" hreflang="en" href="{_attr(url)}" />',
        f'<link rel="alternate" hreflang="ar" href="{_attr(url)}" />',
        f'<link rel="alternate" hreflang="x-default" href="{_attr(url)}" />',
        '<meta property="og:type" content="website" />',
        f'<meta property="og:title" content="{_attr(og_title)}" />',
        f'<meta property="og:description" content="{_attr(description)}" />',
        f'<meta property="og:url" content="{_attr(url)}" />',
        f'<meta property="og:locale" content="{"ar_EG" if lang == "ar" else "en_US"}" />',
        f'<meta name="twitter:title" content="{_attr(og_title)}" />',
        f'<meta name="twitter:description" content="{_attr(description)}" />',
    ]
    if json_ld:
        parts.append(json_ld_script(json_ld))
    return "\n    ".join(parts)


# Tags of the built index.html that the injected block replaces (the rest, e.g. og:image, stays).
_REPLACED = [
    re.compile(r"<title>.*?</title>\s*", re.S | re.I),
    re.compile(r'<meta\s+name="description"[^>]*>\s*', re.I),
    re.compile(r'<link\s+rel="canonical"[^>]*>\s*', re.I),
    re.compile(r'<meta\s+property="og:(?:title|description|url|type|locale)"[^>]*>\s*', re.I),
    re.compile(r'<meta\s+name="twitter:(?:title|description)"[^>]*>\s*', re.I),
]


def inject_head(index_html: str, head_block: str, lang: str = "en") -> str:
    out = index_html
    for rx in _REPLACED:
        out = rx.sub("", out)
    if lang == "ar":
        out = re.sub(r'<html\s+lang="en"', '<html lang="ar"', out, count=1)
    if "</head>" not in out.lower():
        return out
    idx = out.lower().rindex("</head>")
    return out[:idx] + "    " + head_block + "\n  " + out[idx:]


def read_index() -> str | None:
    """The built SPA index.html, cached until the file changes. None when it cannot be read."""
    path = getattr(settings, "FRONTEND_DIST_INDEX", "") or DEFAULT_DIST_INDEX
    try:
        mtime = os.stat(path).st_mtime
    except OSError:
        return None
    c = _index_cache
    if c["path"] == path and c["mtime"] == mtime and c["html"] is not None:
        return c["html"]
    try:
        with open(path, encoding="utf-8") as fh:
            html = fh.read()
    except OSError:
        return None
    c.update(path=path, mtime=mtime, html=html)
    return html


def _spa(html: str, status: int = 200) -> HttpResponse:
    resp = HttpResponse(html, content_type="text/html; charset=utf-8", status=status)
    resp["Cache-Control"] = "public, max-age=300"
    return resp


def _no_index() -> HttpResponse:
    # nginx falls back to the static index.html on 502/503/504 (deploy/nginx/usam-seo.conf).
    logger.error("FRONTEND_DIST_INDEX is not readable; the SPA head cannot be served by Django")
    return HttpResponse("Service unavailable", status=503, content_type="text/plain")


def _find_job(ident: str):
    from apps.jobs.models import Job

    qs = Job.objects.visible().select_related("company")
    job = qs.filter(slug=ident).first()
    if job is None and ident.isascii() and ident.isdigit() and len(ident) <= 18:
        job = qs.filter(pk=int(ident)).first()
    if job is None:
        try:
            job = qs.filter(uuid=uuid.UUID(ident)).first()
        except ValueError:
            job = None
    return job


def public_company_qs():
    """Companies the public company page shows (also the sitemap rule): active and not merged into another."""
    from apps.jobs.models import Company

    return Company.objects.filter(is_active=True, merged_into__isnull=True)


@require_GET
def job_page(request, slug):
    html = read_index()
    if html is None:
        return _no_index()
    job = _find_job(slug)
    if job is None:
        # Unknown, hidden or rejected slug: the SPA with a 404 status, so it shows its own not-found page, crawlers do
        # not index it and the answer does not reveal which hidden jobs exist.
        return _spa(html, status=404)
    lang = _lang(request)
    origin = _origin()
    description = meta_description(job.title, job.company.name, job.location, job.description, lang)
    ld = job_posting_json_ld(job, origin) if job_is_open(job) else None
    title = f"{job.title} {JOINERS[lang]} {job.company.name}"
    block = head_html(title=title, description=description, url=f"{origin}/jobs/{quote(job.slug, safe='')}",
                      lang=lang, json_ld=ld)
    return _spa(inject_head(html, block, lang))


@require_GET
def company_page(request, slug):
    from apps.core import flags

    html = read_index()
    if html is None:
        return _no_index()
    company = public_company_qs().filter(slug=slug).first()
    if company is None or not flags.is_enabled("companies_directory", default=True):
        return _spa(html, status=404 if company is None else 200)
    lang = _lang(request)
    origin = _origin()
    about = company.snippet or company.description or company.about or ""
    description = meta_description(company.name, "", "", about, lang)
    block = head_html(title=company.name, description=description,
                      url=f"{origin}/companies/{quote(company.slug, safe='')}", lang=lang,
                      json_ld=organization_json_ld(company, origin))
    return _spa(inject_head(html, block, lang))

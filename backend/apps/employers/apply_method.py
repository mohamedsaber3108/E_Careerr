"""How an employer-posted job takes applications, and the direct-apply rules for an external URL.

A posting uses ONE method:
  - "quick": candidates apply on E-Career (native quick apply, switch `native_quick_apply`). No external URL.
  - "external": candidates are sent to the employer's own page. The URL must pass the same checks as every other
    direct apply link: not an aggregator, on the company's own domain or on a known ATS board that is the company's,
    and (checked later, in the background) reachable with the vacancy still shown.

The method is derived, not stored: an empty `apply_url` means "quick". Until the background check passes,
`apply_url_verified` stays false, so the mirrored job shows no external Apply button (Job.can_apply_direct).

Error codes are stable strings; the web form shows its own English and Arabic text for each code.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from apps.verification.models import is_blocked_domain

QUICK = "quick"
EXTERNAL = "external"

MESSAGES = {
    "apply_url_required": "Enter the application URL, or choose quick apply on E-Career.",
    "apply_url_invalid": "Enter a full web address that starts with https://",
    "apply_url_aggregator": "Job boards and aggregators (LinkedIn, Indeed, Wuzzuf, Bayt and similar) cannot be the apply page.",
    "apply_url_not_company_domain": "The apply page must be on your company's own domain or on your company's page at a known applicant tracking system.",
    "company_domain_missing": "Add your company website to your company profile before using an external apply page.",
}


def method_of(apply_url: str) -> str:
    return EXTERNAL if (apply_url or "").strip() else QUICK


def host_of(url: str) -> str:
    try:
        parts = urlsplit((url or "").strip())
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https"):
        return ""
    return (parts.hostname or "").lower().removeprefix("www.")


def _under(host: str, domain: str) -> bool:
    return bool(domain) and (host == domain or host.endswith("." + domain))


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def company_domains(company) -> set[str]:
    """The domains the company is known to own: its domain field, website and careers page."""
    out = set()
    for raw in (getattr(company, "domain", ""), getattr(company, "website", ""), getattr(company, "careers_page_url", "")):
        raw = (raw or "").strip().lower()
        if not raw:
            continue
        host = host_of(raw) or host_of("https://" + raw)
        if host and not _is_shared_host(host):
            out.add(host)
    return out


# Hosts many unrelated people share: a company "website" here proves nothing about who owns a URL under it.
SHARED_HOSTS = (
    "bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd", "cutt.ly", "rebrand.ly", "linktr.ee",
    "wixsite.com", "wordpress.com", "blogspot.com", "weebly.com", "github.io", "netlify.app", "vercel.app",
    "herokuapp.com", "pages.dev", "web.app", "firebaseapp.com", "notion.site", "carrd.co", "sites.google.com",
    "google.com", "facebook.com", "linkedin.com", "instagram.com", "x.com", "twitter.com",
)


def _is_shared_host(host: str) -> bool:
    """An ATS board host, a link shortener, a free-hosting domain or a social site."""
    from apps.scraper.pipeline.employer_resolver import ATS_HOSTS

    return any(_under(host, d) for d in ATS_HOSTS + SHARED_HOSTS)


def _ats_board_of_company(url: str, host: str, company) -> bool:
    """A known ATS host where the company's own name is the board: a subdomain label or the first path segment."""
    from apps.scraper.pipeline.employer_resolver import ATS_HOSTS

    if not any(_under(host, d) for d in ATS_HOSTS):
        return False
    tokens = {t for t in (_norm(getattr(company, "slug", "")), _norm(getattr(company, "name", ""))) if len(t) >= 3}
    if not tokens:
        return False
    labels = host.split(".")[:-2]
    segments = [s for s in urlsplit(url).path.split("/") if s][:2]
    for piece in labels + segments:
        n = _norm(piece)
        if n and n in tokens:  # exact: board "acmeevil" is not company "Acme"
            return True
    return False


def check_external_apply_url(url: str, company) -> str | None:
    """None when the URL may be a direct apply page for this company, else an error code from MESSAGES."""
    url = (url or "").strip()
    if not url:
        return "apply_url_required"
    host = host_of(url)
    if not host:
        return "apply_url_invalid"
    if is_blocked_domain(host):
        return "apply_url_aggregator"
    domains = company_domains(company)
    if any(_under(host, d) for d in domains):
        return None
    if _ats_board_of_company(url, host, company):
        return None
    return "apply_url_not_company_domain" if domains else "company_domain_missing"


def message_for(code: str) -> str:
    """English text with the code in front, so the web form can show its own text in either language."""
    return f"[{code}] {MESSAGES[code]}"

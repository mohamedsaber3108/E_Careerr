"""Gap audit G1 to G4: branded inline emails, sitemap and robots, server-side head for job and company pages,
payment-webhook and email-delivery lines on the admin system health page."""
import datetime
import json
import re
from datetime import timedelta
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, override_settings
from django.utils import timezone

from apps.core import email_brand, seo, seo_head
from apps.jobs.models import Company, Job
from apps.notifications.models import UserNotification

pytestmark = pytest.mark.django_db
User = get_user_model()
LOGO = "usam-jobs-email-logo.png?v=2"
INDEX = ('<!doctype html><html lang="en"><head><meta charset="UTF-8" />'
         '<title>USAM Generic</title><meta name="description" content="generic" />'
         '<link rel="canonical" href="https://jobs.usamif.com" />'
         '<meta property="og:title" content="generic" /><meta property="og:image" content="https://x/og.png" />'
         '<meta name="twitter:title" content="generic" /></head>'
         '<body><div id="root"></div><script type="module" src="/assets/app.js"></script></body></html>')


# ── G1: branded inline emails ─────────────────────────────────────────────────────────────────
def _user(email="gap@example.test", **attrs):
    u = User.objects.create_user(email=email, password="Str0ng-pass-123!")
    for k, v in attrs.items():
        setattr(u, k, v)
    return u


def test_notification_email_has_logo_brand_colours_and_stays_escaped():
    from apps.notifications import tasks

    u = _user()
    n = UserNotification.objects.create(user=u, notification_type="system", title="<b>Hi</b>", message="Body & more",
                                        related_url="/app/jobs/x")
    html = tasks._build_notification_html(n)
    assert LOGO in html and "#0A3836" in html and "#F8F6F1" in html
    assert "#3498db" not in html and "#2c3e50" not in html
    assert "&lt;b&gt;Hi&lt;/b&gt;" in html and "<b>Hi</b>" not in html
    assert 'lang="en"' in html and 'dir="ltr"' in html


def test_notification_and_digest_emails_render_in_arabic_with_rtl():
    from apps.notifications import tasks

    u = _user("gap-ar@example.test", preferred_language="ar")
    n = UserNotification.objects.create(user=u, notification_type="system", title="t", message="m",
                                        related_url="https://example.test/a")
    one = tasks._build_notification_html(n)
    digest = tasks._build_digest_html(u, UserNotification.objects.filter(pk=n.pk))
    for html in (one, digest):
        assert 'dir="rtl"' in html and 'lang="ar"' in html and LOGO in html and "#0A3836" in html
    assert "عرض التفاصيل" in one and "ملخص إشعاراتك" in digest


def test_digest_email_has_logo_and_escapes_titles():
    from apps.notifications import tasks

    u = _user("gap-d@example.test")
    n = UserNotification.objects.create(user=u, notification_type="system", title="<i>x</i>", message="m")
    html = tasks._build_digest_html(u, UserNotification.objects.filter(pk=n.pk))
    assert LOGO in html and "#0A3836" in html and "&lt;i&gt;x&lt;/i&gt;" in html and "<i>x</i>" not in html
    assert "Your Notification Digest" in html


def test_receipt_email_has_logo_brand_colours_and_both_languages():
    from apps.payments import invoices, services
    from apps.payments.models import Invoice, Package, Payment

    user = _user("gap-pay@example.test")
    pkg = Package.objects.create(name="Pro", slug="pro-gap", price_amount=11400, audience="individual")
    order = services.create_order(user=user, package=pkg)
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP", provider="alexbank",
                                 status="pending")
    services.mark_order_paid(order=order, payment=pay)
    invoice = Invoice.objects.get(order=order)
    subject, text, html = invoices._receipt_text(order, invoice)
    assert LOGO in html and "#0A3836" in html and "#F8F6F1" in html
    assert 'dir="ltr"' in html and 'dir="rtl"' in html
    assert invoice.reference in subject and invoice.reference in text


def test_brand_helper_picks_arabic_only_for_arabic_settings():
    assert email_brand.normalize_lang("ar-EG") == "ar" and email_brand.normalize_lang(None) == "en"
    assert email_brand.user_lang(mock.Mock(preferred_language="ar")) == "ar"
    assert email_brand.user_lang(object()) == "en"


# ── G2: sitemap and robots ─────────────────────────────────────────────────────────────────────
def _job(slug, company, **kw):
    data = dict(
        company=company, title="Backend Engineer", slug=slug, location="Cairo", location_type="onsite",
        industry="technology", experience_level="mid", description="Build things", source_url="https://board.example/l/1",
        direct_apply_url="https://acme.example/careers/" + slug, apply_url_verified=True,
        posted_at=datetime.date.today(), quality_state="direct_verified",
    )
    data.update(kw)
    return Job.objects.create(**data)


@pytest.fixture
def site(tmp_path):
    index = tmp_path / "index.html"
    index.write_text(INDEX, encoding="utf-8")
    seo_head._index_cache.update(path=None, mtime=None, html=None)
    cache.delete(seo.SITEMAP_CACHE_KEY)
    with override_settings(FRONTEND_URL="https://jobs.usamif.com", FRONTEND_DIST_INDEX=str(index)):
        yield index
    cache.delete(seo.SITEMAP_CACHE_KEY)


def _sitemap_locs():
    body = Client().get("/sitemap.xml").content.decode()
    return re.findall(r"<loc>(.*?)</loc>", body)


def test_sitemap_lists_visible_jobs_and_public_companies_only(site):
    acme = Company.objects.create(name="Acme", slug="acme-gap")
    _job("gap-visible", acme)
    _job("gap-expired", acme, is_expired=True)
    _job("gap-rejected", acme, quality_state="rejected")
    _job("gap-unverified", acme, apply_url_verified=False)
    Company.objects.create(name="Gone", slug="gone-gap", is_active=False)
    target = Company.objects.create(name="Target", slug="target-gap")
    Company.objects.create(name="Dup", slug="dup-gap", merged_into=target)
    locs = _sitemap_locs()
    base = "https://jobs.usamif.com"
    assert f"{base}/jobs/gap-visible" in locs
    assert f"{base}/companies/acme-gap" in locs and f"{base}/companies/target-gap" in locs
    for hidden in ("gap-expired", "gap-rejected", "gap-unverified"):
        assert f"{base}/jobs/{hidden}" not in locs
    assert f"{base}/companies/gone-gap" not in locs and f"{base}/companies/dup-gap" not in locs
    assert f"{base}/jobs" in locs and f"{base}/pricing" in locs


def test_sitemap_has_no_private_pages(site):
    locs = _sitemap_locs()
    assert locs and not any(p in loc for loc in locs for p in ("/app/", "/admin", "/api/", "/accounts/", "/login"))


def test_sitemap_leaves_companies_out_when_the_directory_is_off(site):
    from apps.core.models import FeatureFlag

    Company.objects.create(name="Acme", slug="acme-off")
    FeatureFlag.objects.update_or_create(key="companies_directory", defaults={"is_enabled": False, "label": "x"})
    from apps.core import flags
    if hasattr(flags, "_cache_clear"):
        flags._cache_clear()
    cache.delete(seo.SITEMAP_CACHE_KEY)
    with mock.patch("apps.core.flags.is_enabled", return_value=False):
        assert not [loc for loc in _sitemap_locs() if "/companies/" in loc]


def test_robots_txt_is_answered_by_django_and_closes_private_paths(site):
    r = Client().get("/robots.txt")
    body = r.content.decode()
    assert r.status_code == 200 and r["Content-Type"].startswith("text/plain")
    for p in ("/api/", "/admin/", "/app/", "/accounts/", "/ws/"):
        assert f"Disallow: {p}" in body
    assert "Sitemap: https://jobs.usamif.com/sitemap.xml" in body


def test_nginx_snippet_routes_exactly_the_seo_paths():
    from pathlib import Path

    conf = (Path(__file__).resolve().parents[4] / "deploy" / "nginx" / "usam-seo.conf").read_text()
    assert "location = /sitemap.xml" in conf and "location = /robots.txt" in conf
    assert "location ~ ^/(jobs|companies)/[^/]+/?$" in conf
    nginx = (Path(__file__).resolve().parents[4] / "deploy" / "nginx.conf").read_text()
    for header in re.findall(r"proxy_set_header [^;]+;", nginx.split("location /api/ {")[1].split("}")[0]):
        assert header in conf


# ── G3: server-side head ───────────────────────────────────────────────────────────────────────
def _jsonld(html):
    m = re.search(r'<script type="application/ld\+json" id="server-jsonld">(.*?)</script>', html, re.S)
    return json.loads(m.group(1)) if m else None


def test_active_job_page_has_head_tags_and_jobposting(site):
    acme = Company.objects.create(name="Acme", slug="acme-j1", website="https://acme.example")
    _job("gap-active", acme, salary_min=100, salary_max=200, salary_currency="EGP", employment_type="full_time")
    r = Client().get("/jobs/gap-active")
    html = r.content.decode()
    assert r.status_code == 200 and "<title>Backend Engineer at Acme | USAM Jobs</title>" in html
    assert '<link rel="canonical" href="https://jobs.usamif.com/jobs/gap-active" />' in html
    assert 'property="og:title" content="Backend Engineer at Acme | USAM Jobs"' in html
    assert 'og:image" content="https://x/og.png"' in html  # untouched tags stay
    assert "USAM Generic" not in html and html.count("<title>") == 1
    ld = _jsonld(html)
    assert ld["@type"] == "JobPosting" and ld["title"] == "Backend Engineer" and ld["directApply"] is True
    assert ld["hiringOrganization"]["sameAs"] == "https://acme.example"
    assert ld["baseSalary"]["currency"] == "EGP" and ld["employmentType"] == "FULL_TIME"
    # the SPA still boots from the same shell
    assert '<div id="root"></div>' in html and '<script type="module" src="/assets/app.js"></script>' in html


def test_expired_job_page_has_a_head_but_no_jobposting(site):
    acme = Company.objects.create(name="Acme", slug="acme-j2")
    _job("gap-isexp", acme, is_expired=True)
    _job("gap-late", acme, deadline=datetime.date.today() - timedelta(days=2))
    _job("gap-nolink", acme, apply_url_verified=False)
    for slug in ("gap-isexp", "gap-late", "gap-nolink"):
        html = Client().get(f"/jobs/{slug}").content.decode()
        assert "Backend Engineer at Acme" in html and "application/ld+json" not in html, slug


def test_aggregator_website_is_not_put_into_the_markup(site):
    acme = Company.objects.create(name="Acme", slug="acme-j3", website="https://www.linkedin.com/company/acme")
    _job("gap-agg", acme)
    ld = _jsonld(Client().get("/jobs/gap-agg").content.decode())
    assert "sameAs" not in ld["hiringOrganization"]


def test_unknown_job_and_company_slug_return_404_with_the_spa(site):
    for path in ("/jobs/nope-nope", "/companies/nope-nope"):
        r = Client().get(path)
        html = r.content.decode()
        assert r.status_code == 404 and '<div id="root"></div>' in html and "USAM Generic" in html


def test_hidden_job_does_not_leak_its_title(site):
    acme = Company.objects.create(name="Acme", slug="acme-j4")
    _job("gap-hidden", acme, title="Secret Title", quality_state="rejected")
    r = Client().get("/jobs/gap-hidden")
    html = r.content.decode()
    assert r.status_code == 404 and "Secret Title" not in html and "USAM Generic" in html


def test_jobposting_description_is_trimmed_to_5000_characters(site):
    acme = Company.objects.create(name="Acme", slug="acme-j5")
    _job("gap-long", acme, description="x" * 9000)
    ld = _jsonld(Client().get("/jobs/gap-long").content.decode())
    assert len(ld["description"]) == 5000


def test_job_page_head_and_jsonld_are_xss_safe(site):
    evil = Company.objects.create(name='<script>alert(1)</script>"x', slug="evil-co", is_verified=True,
                                  snippet="</script><script>alert(2)</script>")
    _job("gap-xss", evil, title='</title><script>alert(3)</script>', description='"><img src=x onerror=alert(4)>',
         location="<b>Cairo</b>")
    html = Client().get("/jobs/gap-xss").content.decode()
    assert "<script>alert" not in html and "<img src=x" not in html and "</title><script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    ld = _jsonld(html)  # still valid JSON, so the data never closed the script tag
    assert ld["title"] == '</title><script>alert(3)</script>'
    page = Client().get("/companies/evil-co").content.decode()
    assert "<script>alert" not in page and _jsonld(page)["description"] == "</script><script>alert(2)</script>"


def test_company_page_head_and_organization_jsonld_for_verified_only(site):
    Company.objects.create(name="Verified Co", slug="ver-co", is_verified=True, snippet="We build bridges",
                           website="https://ver.example")
    Company.objects.create(name="Plain Co", slug="plain-co", snippet="Plain")
    ok = Client().get("/companies/ver-co/").content.decode()
    assert "<title>Verified Co | USAM Jobs</title>" in ok
    assert 'href="https://jobs.usamif.com/companies/ver-co"' in ok
    assert _jsonld(ok)["@type"] == "Organization"
    plain = Client().get("/companies/plain-co").content.decode()
    assert "<title>Plain Co | USAM Jobs</title>" in plain and "application/ld+json" not in plain


def test_inactive_and_merged_companies_are_the_spa_404(site):
    Company.objects.create(name="Gone", slug="gone-co", is_active=False)
    assert Client().get("/companies/gone-co").status_code == 404


def test_arabic_query_switches_the_language_of_the_head(site):
    acme = Company.objects.create(name="Acme", slug="acme-j5")
    _job("gap-ar", acme)
    html = Client().get("/jobs/gap-ar?lang=ar").content.decode()
    assert "Backend Engineer في Acme" in html and '<html lang="ar"' in html and 'content="ar_EG"' in html


def test_missing_index_file_gives_503_so_nginx_falls_back_to_the_static_spa(tmp_path):
    seo_head._index_cache.update(path=None, mtime=None, html=None)
    with override_settings(FRONTEND_DIST_INDEX=str(tmp_path / "missing.html")):
        assert Client().get("/jobs/anything").status_code == 503


def test_index_is_cached_until_the_file_changes(site):
    assert seo_head.read_index() == INDEX
    with mock.patch("builtins.open", side_effect=AssertionError("re-read")):
        assert seo_head.read_index() == INDEX
    import os
    site.write_text(INDEX.replace("generic", "changed"), encoding="utf-8")
    os.utime(site, (1, 1))
    seo_head._index_cache.update(mtime=0)
    assert "changed" in seo_head.read_index()


def test_other_paths_are_not_taken_by_the_seo_routes(site):
    assert Client().get("/jobs/a/b").status_code == 404
    assert Client().post("/jobs/gap-x").status_code == 405


# ── G4: health lines ───────────────────────────────────────────────────────────────────────────
@pytest.fixture
def boss():
    u = User.objects.create_user(email="gap-boss@example.test", password="Str0ng-pass-123!", role="candidate")
    u.is_staff = u.is_superuser = True
    u.save(update_fields=["is_staff", "is_superuser"])
    return u


@pytest.fixture
def probes_off():
    with override_settings(ADMIN_MFA_REQUIRED=False,
                           STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage"), \
            mock.patch("apps.core.admin_pages_ops._celery_queues", return_value=[]), \
            mock.patch("apps.core.admin_api_health._live_checks",
                       return_value=[{"name": "Database", "status": "healthy", "message": "ok"}]):
        yield


def _health(user):
    from django.urls import reverse

    c = Client()
    c.force_login(user)
    return c.get(reverse("admin:ops_health"))


def test_health_page_shows_webhook_and_email_delivery_counts(boss, probes_off):
    from apps.emails.models import EmailLog
    from apps.payments.models import WebhookEvent

    WebhookEvent.objects.create(provider="alexbank", provider_event_id="e1", status="processed")
    WebhookEvent.objects.create(provider="alexbank", provider_event_id="e2", status="failed", error="boom")
    old = WebhookEvent.objects.create(provider="alexbank", provider_event_id="e3", status="failed")
    WebhookEvent.objects.filter(pk=old.pk).update(received_at=timezone.now() - timedelta(days=3))
    EmailLog.objects.create(recipient="a@example.test", subject="s")
    EmailLog.objects.create(recipient="b@example.test", subject="s", failed=True, error_message="smtp down")
    r = _health(boss)
    body = r.content.decode()
    assert r.status_code == 200
    assert "Payment webhooks and email delivery" in body
    assert "Payment webhooks: last event" in body and "2 events in the last 24 hours" in body
    assert "Payment webhooks: failed, 24 hours" in body and "Email delivery: failed, 24 hours" in body
    from apps.core import admin_pages_ops as ops

    with mock.patch.object(ops, "_badge", side_effect=lambda text, kind="info": str(text)):
        rows = ops._delivery_rows()
    assert [int(r[1]) for r in rows[1:]] == [1, 1, 1]  # webhooks failed, mail sent, mail failed (24 hours only)
    assert "boom" not in body and "smtp down" not in body  # no payload or error text on the page


def test_health_page_with_no_events_says_so(boss, probes_off):
    body = _health(boss).content.decode()
    assert "No event yet" in body and "No failed event" in body and "No failed email" in body


def test_delivery_lines_have_arabic_text():
    from django.utils import translation

    from apps.core import admin_pages_ops as ops

    with translation.override("ar"), mock.patch.object(ops, "_badge", side_effect=lambda t, k="info": str(t)):
        rows = [[str(c) for c in r] for r in ops._delivery_rows()]
    assert rows[0][0] == "خطافات الويب للدفع: آخر حدث" and rows[3][0].startswith("تسليم البريد")
    assert rows[0][1] == "لا يوجد حدث بعد"

"""Admin control plane: CMS, redirects, media, analytics dashboards, builders, dictionary, win-back
(spec 04 req 4, spec 08 req 4 and 5, master spec sections 7 and 10)."""
import json
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client
from django.urls import reverse

from apps.analytics import dictionary
from apps.analytics import admin as _analytics_admin  # noqa: F401  (registers the admin pages)
from apps.analytics.models import DailyPick, SavedReport, Segment, WinbackDraft
from apps.core import admin_cms  # noqa: F401  (registers the CMS admin)
from apps.core.models import ApprovalRequest, AuditEvent
from apps.core.models_cms import CmsBlock, CmsVersion
from apps.core.redirects import Redirect

User = get_user_model()
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clear(settings):
    from apps.core.models import FeatureFlag

    # The CMS and analytics pages are gated by these switches (spec 01 req 1.2).
    for key in ("cms_console", "analytics_console"):
        FeatureFlag.objects.update_or_create(key=key, defaults={"label": key, "is_enabled": True})
    cache.clear()
    settings.STORAGES = {"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                         "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}


def _staff(email, role="admin"):
    u = User.objects.create_user(email=email, password=None, role=role, is_staff=True)
    c = Client()
    c.force_login(u)
    return c, u


def _plain(email="plain-cms@example.test"):
    return _staff(email, role="jobseeker")[0]


def _audited(action):
    return AuditEvent.objects.filter(action=action).exists()


# ── CMS ──
def _block(user, content_en=None, content_ar=None):
    from apps.core import cms

    b = CmsBlock.objects.create(page="home", key="hero", title="Hero", created_by=user)
    cms.add_version(b, user=user, content_en=content_en or {"title": "Hi", "cta_url": "/jobs"},
                    content_ar=content_ar or {"title": "مرحبا", "cta_url": "/jobs"})
    return b


def test_cms_pages_200_for_permitted_and_refused_without_the_role():
    c, u = _staff("cms-a@example.test")
    b = _block(u)
    for url in (reverse("admin:core_cmsblock_changelist"), reverse("admin:core_cmsblock_add"),
                reverse("admin:core_cmsblock_editor", args=[b.uuid]), reverse("admin:core_cmsversion_changelist"),
                reverse("admin:core_redirect_changelist"), reverse("admin:core_redirect_add"),
                reverse("admin:core_media_changelist"), reverse("admin:core_media_add"), reverse("admin:cms_preview"),
                reverse("admin:cms_preview") + "?page=home"):
        assert c.get(url).status_code == 200, url
    assert c.get(reverse("admin:core_cmsblock_changelist"), {"q": "hero", "page": "home"}).status_code == 200
    p = _plain()
    for url in (reverse("admin:core_cmsblock_editor", args=[b.uuid]), reverse("admin:cms_preview"),
                reverse("admin:core_cmsblock_changelist")):
        assert p.get(url).status_code in (302, 403)


def test_new_block_creates_a_draft_version_and_is_audited():
    c, _u = _staff("cms-b@example.test")
    r = c.post(reverse("admin:core_cmsblock_add"), {
        "page": "home", "key": "banner-1", "title": "Banner", "note": "first",
        "content_en": json.dumps({"text": "Hello", "link": "/pricing"}),
        "content_ar": json.dumps({"text": "أهلا", "link": "/pricing"})})
    assert r.status_code == 302, r.content[:300]
    v = CmsVersion.objects.get(block__key="banner-1")
    assert v.status == "draft" and v.number == 1
    assert _audited("cms.block_create")


@pytest.mark.parametrize("link", ["javascript:alert(1)", "//evil.example", "/x?next=https://evil.example"])
def test_unsafe_links_are_refused_in_content(link):
    c, _u = _staff("cms-c@example.test")
    r = c.post(reverse("admin:core_cmsblock_add"), {
        "page": "home", "key": "bad", "title": "", "content_en": json.dumps({"href": link}), "content_ar": ""})
    assert r.status_code == 200 and not CmsBlock.objects.filter(key="bad").exists()


def test_approve_publish_schedule_and_rollback_through_the_editor():
    c, u = _staff("cms-d@example.test")
    b = _block(u)
    url = reverse("admin:core_cmsblock_editor", args=[b.uuid])
    assert c.post(url, {"action": "approve", "number": 1}).status_code == 302
    assert CmsVersion.objects.get(block=b, number=1).status == "approved"
    c.post(url, {"action": "publish", "number": 1})
    assert CmsVersion.objects.get(block=b, number=1).status == "published"
    c.post(url, {"action": "new_version", "content_en": json.dumps({"title": "Two"}),
                 "content_ar": json.dumps({"title": "اثنان"}), "note": "v2"})
    c.post(url, {"action": "publish", "number": 2, "publish_at": "2999-01-01T10:00"})
    v2 = CmsVersion.objects.get(block=b, number=2)
    assert v2.status == "published" and v2.publish_at.year == 2999  # scheduled, not live yet
    from apps.core import cms

    assert cms.live_version(b).number == 1
    c.post(url, {"action": "rollback", "number": 1})
    assert CmsVersion.objects.filter(block=b, number=3, status="published").exists()
    for name in ("cms.version_approve", "cms.version_publish", "cms.version_create", "cms.rollback"):
        assert _audited(name), name
    assert c.get(url + "?v=2").status_code == 200


def test_publish_needs_a_step_up_code_when_two_step_is_on():
    c, u = _staff("cms-e@example.test")
    b = _block(u)
    url = reverse("admin:core_cmsblock_editor", args=[b.uuid])
    with mock.patch("apps.core.admin_cms.mfa.mfa_required_setting", return_value=True), \
            mock.patch("apps.core.admin_cms.mfa.get_device", return_value=None):
        c.post(url, {"action": "publish", "number": 1})
    assert CmsVersion.objects.get(block=b, number=1).status == "draft"


def test_ai_draft_cannot_be_published_before_a_person_approves():
    from apps.core import cms

    c, u = _staff("cms-f@example.test")
    b = CmsBlock.objects.create(page="home", key="ai", created_by=u)
    cms.create_ai_draft(b, content_en={"title": "A"}, content_ar={"title": "ا"})
    c.post(reverse("admin:core_cmsblock_editor", args=[b.uuid]), {"action": "publish", "number": 1})
    assert CmsVersion.objects.get(block=b, number=1).status == "draft"


def test_versions_are_read_only():
    c, u = _staff("cms-g@example.test")
    b = _block(u)
    v = b.versions.first()
    assert c.get(reverse("admin:core_cmsversion_add")).status_code in (403, 302)
    assert c.get(reverse("admin:core_cmsversion_change", args=[v.pk])).status_code == 200


def test_redirects_reject_unsafe_targets_loops_and_save_good_ones():
    c, u = _staff("cms-h@example.test")
    add = reverse("admin:core_redirect_add")
    base = {"status_code": 301, "is_active": "on", "note": ""}
    for bad in ("javascript:alert(1)", "https://evil.example/x", "//evil.example", "/ok?next=https://evil.example"):
        assert c.post(add, {**base, "source": "/old", "target": bad}).status_code == 200
    assert not Redirect.objects.exists()
    assert c.post(add, {**base, "source": "/old", "target": "/jobs"}).status_code == 302
    assert Redirect.objects.get(source="/old").target == "/jobs"
    assert c.post(add, {**base, "source": "/jobs", "target": "/old"}).status_code == 200  # loop
    assert c.post(add, {**base, "source": "/admin/x", "target": "/jobs"}).status_code == 200  # reserved
    assert _audited("admin.add")
    assert c.get(reverse("admin:core_redirect_changelist"), {"q": "old", "is_active__exact": "1"}).status_code == 200


# ── dashboards, dictionary ──
def test_dashboards_and_dictionary_render_real_numbers_and_refuse_other_roles():
    c, _u = _staff("an-a@example.test")
    for name in ("candidate", "company", "scraping", "revenue"):
        r = c.get(reverse(f"admin:analytics_{name}"), {"days": 7})
        assert r.status_code == 200, name
        assert "data-metric" in r.content.decode()
    html = c.get(reverse("admin:analytics_dictionary")).content.decode()
    assert all(m.key in html for m in dictionary.METRICS)
    assert c.get(reverse("admin:analytics_dictionary"), {"dashboard": "revenue"}).status_code == 200
    p = _plain("an-plain@example.test")
    for name in ("analytics_candidate", "analytics_dictionary", "analytics_winback", "analytics_segment_builder"):
        assert p.get(reverse(f"admin:{name}")).status_code in (302, 403)


def test_dashboard_numbers_match_the_service():
    from apps.analytics import dashboards

    _c, u = _staff("an-b@example.test")
    c = Client()
    c.force_login(u)
    html = c.get(reverse("admin:analytics_candidate"), {"days": 30}).content.decode()
    data = dashboards.build("candidate", 30)
    assert f'data-metric="signups"' in html and str(data["metrics"]["signups"]) in html


# ── segment and report builders ──
def test_segment_builder_previews_and_saves():
    c, u = _staff("an-c@example.test")
    url = reverse("admin:analytics_segment_builder")
    assert c.get(url).status_code == 200
    data = {"name": "Recent", "description": "d", "match": "any", "rules": "signed_up within 30\nrole is jobseeker",
            "exclude": "status is banned"}
    r = c.post(url, {**data, "action": "preview"})
    assert r.status_code == 200 and "segment-preview" in r.content.decode()
    assert not Segment.objects.exists()
    assert c.post(url, {**data, "action": "save"}).status_code == 302
    seg = Segment.objects.get(name="Recent")
    assert seg.definition["match"] == "any" and len(seg.definition["rules"]) == 2 and len(seg.definition["exclude"]) == 1
    assert _audited("analytics.segment.save")
    bad = c.post(url, {**data, "name": "Bad", "rules": "nope is 1", "action": "save"})
    assert bad.status_code == 200 and not Segment.objects.filter(name="Bad").exists()
    assert c.get(reverse("admin:analytics_segment_changelist"), {"q": "rec"}).status_code == 200
    assert c.get(url, {"id": seg.pk}).status_code == 200


def test_segment_admin_add_and_saved_report_with_schedule():
    c, u = _staff("an-d@example.test")
    r = c.post(reverse("admin:analytics_segment_add"), {"name": "S2", "description": "", "match": "all",
                                                        "rules": "never_signed_in is true", "exclude": ""})
    assert r.status_code == 302
    seg = Segment.objects.get(name="S2")
    r = c.post(reverse("admin:analytics_savedreport_add"), {
        "name": "Weekly", "dashboards": ["candidate", "revenue"], "days": 30, "segment": seg.pk,
        "schedule": "weekly", "formats": "csv", "recipients": str(u.pk), "enabled": "on"})
    assert r.status_code == 302, r.content[:400]
    rep = SavedReport.objects.get(name="Weekly")
    assert rep.schedule == "weekly" and rep.recipients == [u.pk]
    assert c.get(reverse("admin:analytics_savedreport_changelist"), {"schedule__exact": "weekly"}).status_code == 200
    nobody = User.objects.create_user(email="no-reports@example.test", password=None, role="jobseeker")
    r = c.post(reverse("admin:analytics_savedreport_add"), {
        "name": "Bad", "dashboards": ["candidate"], "days": 30, "schedule": "none", "formats": "csv",
        "recipients": str(nobody.pk), "enabled": "on"})
    assert r.status_code == 200 and not SavedReport.objects.filter(name="Bad").exists()


# ── win-back ──
def _draft(user, **kw):
    return WinbackDraft.objects.create(kind="inactive_candidates", subject_en="Hi", body_en="We miss you",
                                       subject_ar="مرحبا", body_ar="نفتقدك", created_by=user, **kw)


def test_winback_pages_show_rules_and_lists_without_sending():
    c, u = _staff("wb-a@example.test")
    d = _draft(u)
    html = c.get(reverse("admin:analytics_winback")).content.decode()
    assert "winback-rules" in html and "winback-groups" in html
    assert c.get(reverse("admin:analytics_winback_draft", args=[d.pk])).status_code == 200
    assert c.post(reverse("admin:analytics_winback"), {"action": "detect"}).status_code == 302
    for name in ("winbackdraft", "winbacktarget", "dailypick"):
        assert c.get(reverse(f"admin:analytics_{name}_changelist"), {"q": "x"}).status_code == 200
    assert c.get(reverse("admin:analytics_winbackdraft_add")).status_code in (403, 302)
    assert c.get(reverse("admin:analytics_dailypick_add")).status_code in (403, 302)
    assert WinbackDraft.objects.count() == 1


def test_winback_ai_draft_stays_draft_and_needs_the_switch():
    c, _u = _staff("wb-b@example.test")
    r = c.post(reverse("admin:analytics_winback"), {"action": "draft", "kind": "inactive_candidates"})
    assert r.status_code == 302 and not WinbackDraft.objects.exists()  # switch is off
    fake = {"subject_en": "Back soon", "body_en": "Your profile is waiting.", "subject_ar": "ننتظرك",
            "body_ar": "ملفك بانتظارك."}
    with mock.patch("apps.analytics.admin_pages.is_enabled", return_value=True), \
            mock.patch("apps.analytics.winback.generate_draft") as gen:
        gen.side_effect = lambda kind, user: WinbackDraft.objects.create(kind=kind, created_by=user, **fake)
        r = c.post(reverse("admin:analytics_winback"), {"action": "draft", "kind": "inactive_candidates"})
    assert r.status_code == 302
    assert WinbackDraft.objects.get().status == "draft"
    assert _audited("analytics.winback.draft")


def test_winback_edit_refuses_offers_then_submit_and_second_person_decides():
    c, u = _staff("wb-c@example.test")
    d = _draft(u)
    url = reverse("admin:analytics_winback_draft", args=[d.pk])
    c.post(url, {"action": "save", "subject_en": "50% discount", "body_en": "x", "subject_ar": "a", "body_ar": "b"})
    d.refresh_from_db()
    assert d.subject_en == "Hi"
    c.post(url, {"action": "save", "subject_en": "Hello again", "body_en": "Come back", "subject_ar": "أهلا",
                 "body_ar": "عد"})
    d.refresh_from_db()
    assert d.subject_en == "Hello again" and _audited("analytics.winback.edit")
    with mock.patch("apps.analytics.winback.audience", return_value=[1, 2, 3]):
        c.post(url, {"action": "submit"})
    d.refresh_from_db()
    assert d.status == "pending" and d.approval_id
    # the requester cannot approve their own request
    c.post(url, {"action": "approve", "note": "ok"})
    assert ApprovalRequest.objects.get(pk=d.approval_id).status == "pending"
    c2, _u2 = _staff("wb-d@example.test")
    assert "decision" in c2.get(url).content.decode()
    c2.post(url, {"action": "reject", "note": "not now"})
    d.refresh_from_db()
    assert ApprovalRequest.objects.get(pk=d.approval_id).status == "rejected"
    assert d.status == "pending" and winback_state(d) == "rejected"


def winback_state(d):
    from apps.analytics import winback

    return winback.state_of(d, ApprovalRequest.objects.get(pk=d.approval_id))


def test_winback_results_and_daily_picks_are_shown_read_only():
    from django.utils import timezone

    c, u = _staff("wb-e@example.test")
    d = _draft(u, status="approved", approved_at=timezone.now(), holdout_share=0.1, audience_size=2)
    r = c.get(reverse("admin:analytics_winback_draft", args=[d.pk]))
    assert r.status_code == 200 and 'id="results"' in r.content.decode()
    from apps.jobs.models import Job

    job = Job.objects.first()
    if job:
        DailyPick.objects.create(user=u, day=timezone.now().date(), job=job, score=1, reasons=["x"])
        assert c.get(reverse("admin:analytics_dailypick_changelist")).status_code == 200


def test_no_secret_text_in_pages():
    c, u = _staff("sec-a@example.test")
    for url in (reverse("admin:analytics_winback"), reverse("admin:analytics_candidate"),
                reverse("admin:core_cmsblock_changelist")):
        body = c.get(url).content.decode().lower()
        assert "secret_key" not in body and "api_key" not in body

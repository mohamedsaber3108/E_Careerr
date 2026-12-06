"""Spec 04 task 5: CMS blocks (versions, approval, publish with step-up, rollback, links) and the flag seeds."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core import cms, rbac
from apps.core.models import AdminRoleAssignment, AuditEvent, FeatureFlag
from apps.core.models_cms import CmsBlock, CmsVersion

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/admin-api/cms/blocks/"
PUBLIC = "/api/v1/core/cms/blocks/"


def _client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def flag_on():
    FeatureFlag.objects.update_or_create(key="cms_console", defaults={"label": "x", "is_enabled": True})


@pytest.fixture
def admin():
    return User.objects.create_user(email="cms-adm@example.test", password=None, role="admin")


@pytest.fixture
def reviewer():
    u = User.objects.create_user(email="cms-rev@example.test", password=None)
    AdminRoleAssignment.objects.create(user=u, role="content_reviewer")
    return u


BODY = {"page": "home", "key": "hero", "content_en": {"title": "Find work", "cta_url": "/jobs"},
        "content_ar": {"title": "ابحث عن عمل", "cta_url": "/jobs"}}


def _block(admin, **over):
    r = _client(admin).post(BASE, {**BODY, **over}, format="json")
    assert r.status_code == 201, r.content
    return r.json()["data"]


def test_permission_keys_are_catalogued_in_both_languages():
    assert "content.publish" in rbac.PERMISSIONS and "content.publish" in rbac.PERMISSION_LABELS_AR
    assert "content.publish" not in rbac.ROLE_BUNDLES["content_reviewer"][2]


def test_flag_off_refuses_admin_and_public_is_empty(admin):
    assert _client(admin).get(BASE).status_code == 403
    assert APIClient().get(PUBLIC + "?page=home").json()["data"]["blocks"] == {}


def test_reviewer_can_draft_but_not_publish(flag_on, reviewer):
    d = _block(reviewer)
    assert d["latest_status"] == "draft"
    url = f"{BASE}{d['uuid']}/versions/1/publish/"
    assert _client(reviewer).post(url, {}, format="json").status_code == 403


def test_anonymous_and_candidate_refused(flag_on):
    assert APIClient().get(BASE).status_code in (401, 403)
    u = User.objects.create_user(email="cms-cand@example.test", password=None)
    assert _client(u).get(BASE).status_code == 403


def test_publish_goes_live_and_is_audited(flag_on, admin):
    d = _block(admin)
    assert APIClient().get(PUBLIC + "?page=home&locale=en").json()["data"]["blocks"] == {}
    r = _client(admin).post(f"{BASE}{d['uuid']}/versions/1/publish/", {"reason": "launch"}, format="json")
    assert r.status_code == 200, r.content
    en = APIClient().get(PUBLIC + "?page=home&locale=en").json()["data"]["blocks"]
    ar = APIClient().get(PUBLIC + "?page=home&locale=ar").json()["data"]["blocks"]
    assert en["hero"]["title"] == "Find work" and ar["hero"]["title"] == "ابحث عن عمل"
    ev = AuditEvent.objects.get(action="cms.version_publish")
    assert ev.target == "cms:home/hero" and ev.reason == "launch"
    assert AuditEvent.objects.filter(action="cms.block_create").exists()


def test_publish_needs_step_up_when_mfa_is_on(flag_on, admin):
    d = _block(admin)
    with override_settings(ADMIN_MFA_REQUIRED=True):
        r = _client(admin).post(f"{BASE}{d['uuid']}/versions/1/publish/", {}, format="json")
    assert r.status_code == 403
    assert CmsVersion.objects.get(block__uuid=d["uuid"], number=1).status == "draft"


def test_ai_draft_cannot_go_live_until_a_person_approves(flag_on, admin, reviewer):
    b = CmsBlock.objects.create(page="home", key="banner")
    v = cms.create_ai_draft(b, content_en={"text": "Hi"}, content_ar={"text": "مرحبا"})
    assert v.status == "draft" and v.ai_generated
    url = f"{BASE}{b.uuid}/versions/{v.number}/"
    r = _client(admin).post(url + "publish/", {}, format="json")
    assert r.status_code == 409 and r.json()["errors"]["code"] == "needs_approval"
    assert APIClient().get(PUBLIC + "?page=home").json()["data"]["blocks"] == {}
    assert _client(reviewer).post(url + "approve/", {}, format="json").status_code == 200
    assert _client(admin).post(url + "publish/", {}, format="json").status_code == 200
    assert APIClient().get(PUBLIC + "?page=home").json()["data"]["blocks"]["banner"] == {"text": "Hi"}


def test_new_version_stays_draft_and_live_content_is_unchanged(flag_on, admin):
    d = _block(admin)
    c = _client(admin)
    c.post(f"{BASE}{d['uuid']}/versions/1/publish/", {}, format="json")
    r = c.post(f"{BASE}{d['uuid']}/versions/", {"content_en": {"title": "Edited"}}, format="json")
    assert r.status_code == 201 and r.json()["data"]["number"] == 2 and r.json()["data"]["status"] == "draft"
    assert APIClient().get(PUBLIC + "?page=home").json()["data"]["blocks"]["hero"]["title"] == "Find work"


def test_scheduled_version_is_not_live_before_its_time(flag_on, admin):
    d = _block(admin)
    when = (timezone.now() + timedelta(days=1)).isoformat()
    r = _client(admin).post(f"{BASE}{d['uuid']}/versions/1/publish/", {"publish_at": when}, format="json")
    assert r.status_code == 200
    assert APIClient().get(PUBLIC + "?page=home").json()["data"]["blocks"] == {}
    CmsVersion.objects.filter(block__uuid=d["uuid"]).update(publish_at=timezone.now() - timedelta(minutes=1))
    assert "hero" in APIClient().get(PUBLIC + "?page=home").json()["data"]["blocks"]


def test_rollback_restores_an_older_published_version(flag_on, admin):
    d = _block(admin)
    c = _client(admin)
    c.post(f"{BASE}{d['uuid']}/versions/1/publish/", {}, format="json")
    c.post(f"{BASE}{d['uuid']}/versions/", {"content_en": {"title": "Second"}, "content_ar": {"title": "الثاني"}}, format="json")
    c.post(f"{BASE}{d['uuid']}/versions/2/publish/", {}, format="json")
    assert APIClient().get(PUBLIC + "?page=home").json()["data"]["blocks"]["hero"]["title"] == "Second"
    r = c.post(f"{BASE}{d['uuid']}/rollback/", {"number": 1, "reason": "bad copy"}, format="json")
    assert r.status_code == 201 and r.json()["data"]["number"] == 3
    assert APIClient().get(PUBLIC + "?page=home").json()["data"]["blocks"]["hero"]["title"] == "Find work"
    assert AuditEvent.objects.filter(action="cms.rollback", reason="bad copy").exists()
    assert c.post(f"{BASE}{d['uuid']}/rollback/", {"number": 9}, format="json").status_code == 404


@pytest.mark.parametrize("bad", [
    "javascript:alert(1)", " JaVaScRiPt:alert(1)", "java\tscript:alert(1)", "//evil.example/x", "/\\evil.example",
    "data:text/html,<script>", "ftp://x.example/f", "/login?next=https://evil.example",
    "/go?redirect=//evil.example", "https:///nohost",
])
def test_unsafe_links_are_rejected(flag_on, admin, bad):
    r = _client(admin).post(BASE, {**BODY, "content_en": {"cta_url": bad}}, format="json")
    assert r.status_code == 400 and r.json()["errors"]["code"] == "unsafe_link"
    assert not CmsBlock.objects.exists()


@pytest.mark.parametrize("good", ["/jobs", "/jobs?q=nurse", "https://example.com/a", "mailto:a@example.com", "#faq"])
def test_safe_links_pass(good):
    assert cms.validate_link(good) == ""


def test_script_text_in_a_non_link_field_is_rejected(flag_on, admin):
    r = _client(admin).post(BASE, {**BODY, "content_en": {"title": "javascript:alert(1)"}}, format="json")
    assert r.status_code == 400


def test_duplicate_block_and_bad_slug(flag_on, admin):
    _block(admin)
    assert _client(admin).post(BASE, BODY, format="json").status_code == 409
    assert _client(admin).post(BASE, {**BODY, "key": "Bad Key!"}, format="json").status_code == 400


def test_empty_content_rejected(flag_on, admin):
    r = _client(admin).post(BASE, {"page": "home", "key": "x", "content_en": {}, "content_ar": {}}, format="json")
    assert r.status_code == 400


def test_a_published_version_cannot_be_published_again(flag_on, admin):
    d = _block(admin)
    c = _client(admin)
    assert c.post(f"{BASE}{d['uuid']}/versions/1/publish/", {}, format="json").status_code == 200
    assert c.post(f"{BASE}{d['uuid']}/versions/1/publish/", {}, format="json").status_code == 409


def test_list_and_detail_preview(flag_on, admin):
    d = _block(admin)
    c = _client(admin)
    assert c.get(BASE + "?page=home").json()["data"]["count"] == 1
    det = c.get(f"{BASE}{d['uuid']}/").json()["data"]
    assert det["versions"][0]["content_ar"]["title"] == "ابحث عن عمل"


def test_publish_refuses_a_version_missing_arabic_or_english(flag_on, admin):
    d = _block(admin)
    c = _client(admin)
    only_en = c.post(f"{BASE}{d['uuid']}/versions/", {"content_en": {"title": "Only EN"}}, format="json").json()["data"]
    r = c.post(f"{BASE}{d['uuid']}/versions/{only_en['number']}/publish/", {}, format="json")
    assert r.status_code == 400
    assert "missing_translation" in r.content.decode() and "AR" in r.content.decode()
    only_ar = c.post(f"{BASE}{d['uuid']}/versions/", {"content_ar": {"title": "عربي فقط"}}, format="json").json()["data"]
    r = c.post(f"{BASE}{d['uuid']}/versions/{only_ar['number']}/publish/", {}, format="json")
    assert r.status_code == 400 and "EN" in r.content.decode()
    assert not CmsVersion.objects.filter(block__uuid=d["uuid"], status=CmsVersion.PUBLISHED).exists()

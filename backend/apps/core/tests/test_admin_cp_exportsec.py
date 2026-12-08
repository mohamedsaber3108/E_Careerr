"""Master spec 21.2: unusual-volume alert, export files encrypted at rest, per-dataset export permission."""
import hashlib
import importlib

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client
from django.urls import clear_url_caches

from apps.core import admin_exports, exports
from apps.core.models import AdminNotification, AdminRoleAssignment, AuditEvent, ExportJob

User = get_user_model()


@pytest.fixture(scope="module", autouse=True)
def _routes():
    import config.urls
    from apps.core.admin_upgrade import UpgradeMixin

    mp = pytest.MonkeyPatch()
    mp.setattr(UpgradeMixin, "export_action",
               lambda self, request, *a, **k: admin_exports.governed_export(request, self), raising=False)
    mp.setattr(UpgradeMixin, "export_admin_action",
               lambda self, request, queryset: admin_exports.governed_export(request, self, queryset=queryset),
               raising=False)
    importlib.reload(config.urls)
    clear_url_caches()
    yield
    mp.undo()
    importlib.reload(config.urls)
    clear_url_caches()


@pytest.fixture(autouse=True)
def _clean(settings, tmp_path):
    cache.clear()
    settings.EXPORT_ROOT = str(tmp_path / "exports")
    settings.ADMIN_MFA_REQUIRED = False
    settings.STATICFILES_STORAGE = "django.contrib.staticfiles.storage.StaticFilesStorage"


def _with(email, *perms):
    from apps.core import rbac
    from apps.core.models import CustomRole

    role = CustomRole.objects.create(name=f"role-{email}", permissions=["django_admin.access", *perms])
    u = User.objects.create_user(email=email, password=None, role="jobseeker", is_staff=True)
    AdminRoleAssignment.objects.create(user=u, role=f"{rbac.CUSTOM_PREFIX}{role.pk}")
    return u


def _client(user):
    c = Client()
    c.force_login(user)
    return c


@pytest.fixture
def boss():
    return User.objects.create_user(email="bossx@example.test", password=None, role="admin", is_staff=True)


def _run_user_export(user, reason="encrypt test"):
    pks = list(User.objects.values_list("pk", flat=True))
    job = exports.request_export(user=user, kind=admin_exports.KIND, reason=reason,
                                 params={"model": "accounts.User", "pks": pks})
    exports.run_export(job.pk)
    job.refresh_from_db()
    return job


# ── (1) unusual volume ───────────────────────────────────────────────────────
@pytest.mark.django_db
def test_alert_on_many_exports_is_deduped_and_marked_for_security_summary(boss, settings):
    settings.ADMIN_EXPORT_ALERT_COUNT = 2
    settings.ADMIN_EXPORT_ALERT_ROWS = 10 ** 9
    for _ in range(2):
        _run_user_export(boss)
    assert not AdminNotification.objects.filter(category="security").exists()
    _run_user_export(boss)
    _run_user_export(boss)
    notes = AdminNotification.objects.filter(category="security", dedupe_key=f"export-volume:{boss.pk}")
    assert notes.count() == 1 and notes[0].severity == "high" and notes[0].count >= 2
    assert AuditEvent.objects.filter(action="exports.volume_alert").exists()
    from datetime import timedelta

    from django.utils import timezone

    from apps.monitoring import security_summary

    found = security_summary.detect(timezone.now() - timedelta(hours=1), timezone.now() + timedelta(hours=1))
    assert any(f.rule == "mass_export" for f in found)


@pytest.mark.django_db
def test_alert_on_many_rows(boss, settings):
    settings.ADMIN_EXPORT_ALERT_ROWS = 1
    settings.ADMIN_EXPORT_ALERT_COUNT = 100
    _run_user_export(boss)  # one row: not above 1
    assert not AdminNotification.objects.filter(category="security").exists()
    User.objects.create_user(email="more@example.test", password=None)
    _run_user_export(boss)
    assert AdminNotification.objects.filter(category="security", severity="high").count() == 1


# ── (2) encryption at rest ───────────────────────────────────────────────────
@pytest.mark.django_db
def test_file_is_encrypted_hash_kept_and_download_decrypts(boss):
    job = _run_user_export(boss)
    blob = open(job.file_path, "rb").read()
    assert blob.startswith(exports.ENC_MAGIC) and b"bossx" not in blob and b"Confidential" not in blob
    plain = exports.read_export_bytes(job.file_path)
    assert b"Confidential. Exported by" in plain
    assert job.params["sha256"] == hashlib.sha256(plain).hexdigest()
    c = _client(boss)
    link = c.post(f"/admin/export-job/{job.pk}/", {"action": "link"}).content.decode()
    url = [s for s in link.split('"') if s.startswith("/admin/export-download/")][0].replace("&amp;", "&")
    r = c.get(url)
    assert r.status_code == 200 and b"".join(r.streaming_content) == plain
    ev = AuditEvent.objects.filter(action="exports.download").latest("pk")
    assert ev.after["sha256"] == job.params["sha256"]


@pytest.mark.django_db
def test_old_plaintext_file_still_downloads(boss):
    job = _run_user_export(boss)
    old = b"# Confidential. old\nid\n1\n"
    open(job.file_path, "wb").write(old)
    assert exports.read_export_bytes(job.file_path) == old
    c = _client(boss)
    link = c.post(f"/admin/export-job/{job.pk}/", {"action": "link"}).content.decode()
    url = [s for s in link.split('"') if s.startswith("/admin/export-download/")][0].replace("&amp;", "&")
    assert b"".join(c.get(url).streaming_content) == old


def test_key_derivation_works_with_non_fernet_key(settings):
    settings.FIELD_ENCRYPTION_KEY = "not-a-fernet-key"
    assert exports._fernet().decrypt(exports.encrypt_bytes(b"x")[len(exports.ENC_MAGIC):]) == b"x"
    settings.FIELD_ENCRYPTION_KEY = ""
    assert exports._fernet().decrypt(exports.encrypt_bytes(b"y")[len(exports.ENC_MAGIC):]) == b"y"


# ── (3) per-dataset permission ───────────────────────────────────────────────
def test_required_codes_map():
    from apps.accounts.models_gdpr import AccountDeletionRequest
    from apps.core.models import AdminNotification as AN
    from apps.legal.models import PrivacyRequest
    from apps.payments.models import Subscription

    req = admin_exports.required_export_codes
    assert req(User) == ["exports.run", "users.view", "users.manage"]
    assert "finance.view" in req(Subscription)
    assert req(PrivacyRequest)[-1] == "support.tickets"
    assert req(AccountDeletionRequest)[-1] == "support.tickets"
    assert req(AN) == ["exports.run", "notifications.manage"]


@pytest.mark.django_db
def test_user_export_needs_users_manage_beyond_view_and_exports_run():
    lacking = _with("noman@example.test", "exports.run", "users.view")
    assert _client(lacking).get("/admin/accounts/user/export/").status_code == 403
    ok = _with("withman@example.test", "exports.run", "users.view", "users.manage")
    assert _client(ok).get("/admin/accounts/user/export/").status_code == 200


@pytest.mark.django_db
def test_non_sensitive_dataset_needs_only_view_and_exports_run():
    u = _with("notif@example.test", "exports.run", "notifications.manage")
    assert _client(u).get("/admin/core/adminnotification/export/").status_code == 200
    no_run = _with("norun@example.test", "notifications.manage")
    assert _client(no_run).get("/admin/core/adminnotification/export/").status_code == 403


@pytest.mark.django_db
def test_download_refused_when_extra_code_was_revoked():
    boss = _with("revoked@example.test", "exports.run", "users.view", "users.manage")
    job = _run_user_export(boss)
    c = _client(boss)
    link = c.post(f"/admin/export-job/{job.pk}/", {"action": "link"}).content.decode()
    url = [s for s in link.split('"') if s.startswith("/admin/export-download/")][0].replace("&amp;", "&")
    from apps.core.models import StaffPermissionDeny

    StaffPermissionDeny.objects.create(user=boss, permission="users.manage", reason="test revoke")
    cache.clear()
    assert c.get(url).status_code in (403, 404)

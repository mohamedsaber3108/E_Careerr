"""Spec 07 R4: student verification evidence upload, private storage, audited staff download, 90-day purge."""
import os
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import AuditEvent, FeatureFlag
from apps.payments import promotions, student_evidence
from apps.payments.models import StudentVerification

User = get_user_model()
pytestmark = pytest.mark.django_db
URL = "/api/v1/payments/student-verification/"
ADMIN = "/api/v1/payments/admin/pricing/student-verifications/"
PDF = b"%PDF-1.4\n%fake body for the test\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40
JPG = b"\xff\xd8\xff\xe0" + b"0" * 40


@pytest.fixture(autouse=True)
def _setup(settings, tmp_path):
    settings.EXPORT_ROOT = str(tmp_path / "private")
    FeatureFlag.objects.update_or_create(key=promotions.FLAG, defaults={"label": "Promotions", "is_enabled": True})
    cache.clear()


def _client(email, role="jobseeker"):
    u = User.objects.create_user(email=email, password=None, role=role)
    c = APIClient()
    c.force_authenticate(u)
    return c, u


def _upload(c, data=PDF, name="proof.pdf", institution="Cairo University"):
    return c.post(URL, {"institution": institution, "evidence": SimpleUploadedFile(name, data)}, format="multipart")


def test_accepts_pdf_png_jpg_stores_privately_with_a_random_name(settings):
    for i, (data, ext) in enumerate(((PDF, "pdf"), (PNG, "png"), (JPG, "jpg"))):
        c, u = _client(f"stu{i}@example.test")
        r = _upload(c, data, name="../../evil name.exe")  # the declared name and extension are ignored
        assert r.status_code == 201, r.content
        ref = StudentVerification.objects.get(user=u).evidence_ref
        assert ref.startswith("upload:") and ref.endswith("." + ext) and "evil" not in ref
        path = student_evidence.path_for(ref)
        assert path and os.path.dirname(path) == os.path.join(settings.EXPORT_ROOT, "student_evidence")
        assert not path.startswith(str(settings.MEDIA_ROOT))
        assert oct(os.stat(path).st_mode & 0o777) == "0o600"
    assert len({v.evidence_ref for v in StudentVerification.objects.all()}) == 3


def test_rejects_wrong_type_by_magic_bytes_even_with_a_pdf_name():
    c, u = _client("stu-bad@example.test")
    r = _upload(c, b"MZ\x90\x00 an executable", name="proof.pdf")
    assert r.status_code == 415 and r.json()["errors"]["reason"] == "unsupported_type"
    assert _upload(c, b"", name="a.pdf").status_code == 400
    assert not StudentVerification.objects.exists()
    assert not os.path.isdir(os.path.join(student_evidence.evidence_dir())) or not os.listdir(student_evidence.evidence_dir())


def test_oversize_is_refused_from_the_header_before_the_body_is_read():
    c, _ = _client("stu-big@example.test")
    r = c.post(URL, {"institution": "X"}, format="json", CONTENT_LENGTH=str(student_evidence.MAX_BYTES + 200_000))
    assert r.status_code == 413 and r.json()["errors"]["reason"] == "file_too_large"
    big = PDF + b"0" * (student_evidence.MAX_BYTES + 1)
    r = _upload(c, big)
    assert r.status_code == 413
    assert not StudentVerification.objects.exists()
    exact = PDF + b"0" * (student_evidence.MAX_BYTES - len(PDF))
    assert _upload(c, exact).status_code == 201


def test_a_client_cannot_point_at_someone_elses_file_and_a_refused_request_leaves_no_file():
    c, _ = _client("stu-a@example.test")
    assert _upload(c).status_code == 201
    ref = StudentVerification.objects.get().evidence_ref
    c2, _ = _client("stu-b@example.test")
    r = c2.post(URL, {"institution": "X", "evidence_ref": ref}, format="json")
    assert r.status_code == 400 and r.json()["errors"]["reason"] == "bad_evidence_ref"
    before = set(os.listdir(student_evidence.evidence_dir()))
    assert _upload(c).status_code == 400  # already pending
    assert set(os.listdir(student_evidence.evidence_dir())) == before


def test_only_staff_with_pricing_manage_can_download_and_each_download_is_audited():
    owner, u = _client("stu-own@example.test")
    _upload(owner)
    v = StudentVerification.objects.get(user=u)
    url = f"{ADMIN}{v.uuid}/evidence/"
    stranger, _ = _client("stu-other@example.test")
    assert stranger.get(url).status_code in (401, 403)
    assert owner.get(url).status_code in (401, 403)  # the student has no download route either
    assert APIClient().get(url).status_code in (401, 403)
    staff, _ = _client("stu-staff@example.test", role="admin")
    r = staff.get(url)
    assert r.status_code == 200
    assert b"".join(r.streaming_content) == PDF
    assert r["Content-Type"] == "application/pdf" and r["X-Content-Type-Options"] == "nosniff"
    assert "attachment" in r["Content-Disposition"] and "private" in r["Cache-Control"]
    assert AuditEvent.objects.filter(action="pricing.student.evidence_download", result="allowed").count() == 1
    listed = staff.get(ADMIN).json()["data"]["verifications"][0]
    assert listed["has_evidence"] is True


def test_download_404_for_a_text_ref_and_for_a_forged_path():
    staff, _ = _client("stu-staff2@example.test", role="admin")
    u = User.objects.create_user(email="stu-t@example.test", password=None, role="jobseeker")
    v = StudentVerification.objects.create(user=u, institution="X", evidence_ref="upload:../../etc/passwd")
    assert staff.get(f"{ADMIN}{v.uuid}/evidence/").status_code == 404
    v.evidence_ref = "my student card number"
    v.save()
    assert staff.get(f"{ADMIN}{v.uuid}/evidence/").status_code == 404


def test_staff_can_approve_or_reject_with_a_reason():
    owner, u = _client("stu-dec@example.test")
    _upload(owner)
    v = StudentVerification.objects.get(user=u)
    staff, _ = _client("stu-staff3@example.test", role="admin")
    assert staff.post(f"{ADMIN}{v.uuid}/decide/", {"approve": False}, format="json").status_code == 400
    r = staff.post(f"{ADMIN}{v.uuid}/decide/", {"approve": False, "reason": "unreadable card"}, format="json")
    assert r.status_code == 200 and r.json()["data"]["status"] == "rejected"


def _aged(email, status, days, **kw):
    owner, u = _client(email)
    _upload(owner)
    v = StudentVerification.objects.get(user=u)
    when = timezone.now() - timedelta(days=days)
    StudentVerification.objects.filter(pk=v.pk).update(status=status, decided_at=when, **kw)
    return StudentVerification.objects.get(pk=v.pk)


def test_purge_deletes_files_90_days_after_rejection_or_expiry_only():
    old_rej = _aged("p1@example.test", "rejected", 91)
    new_rej = _aged("p2@example.test", "rejected", 89)
    old_exp = _aged("p3@example.test", "approved", 120, expires_at=timezone.now() - timedelta(days=91))
    live_ok = _aged("p4@example.test", "approved", 120, expires_at=timezone.now() + timedelta(days=30))
    paths = {v.pk: student_evidence.path_for(v.evidence_ref) for v in (old_rej, new_rej, old_exp, live_ok)}
    assert student_evidence.purge_student_evidence() == 2
    for v, gone in ((old_rej, True), (new_rej, False), (old_exp, True), (live_ok, False)):
        assert os.path.exists(paths[v.pk]) is (not gone)
        v.refresh_from_db()
        assert (v.evidence_ref == "deleted") is gone


def test_purge_does_nothing_while_promotions_are_off():
    v = _aged("p5@example.test", "rejected", 200)
    path = student_evidence.path_for(v.evidence_ref)
    FeatureFlag.objects.filter(key=promotions.FLAG).update(is_enabled=False)
    cache.clear()
    assert student_evidence.purge_student_evidence() == 0
    assert os.path.exists(path)


def test_purge_task_is_scheduled_daily():
    from config.celery import app

    entry = {v["task"]: v for v in app.conf.beat_schedule.values()}["apps.payments.student_evidence.purge_student_evidence"]
    assert entry["schedule"].hour == {2} and entry["schedule"].minute == {15}

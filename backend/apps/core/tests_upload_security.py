"""
AUDIT.md 12.5 uploads: real file type, SVG, names, decompression bombs, EXIF, private storage.
Fixtures are tiny synthetic byte strings built here; nothing is real malware.
"""
import io
import os

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from rest_framework.test import APIClient

from apps.core.upload_security import (
    UploadValidator, random_upload_name, sanitize_image, upload_validator,
)

User = get_user_model()

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
HTML = b"<html><script>alert(1)</script></html>"
EXE = b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 64  # a DOS/PE header stub, not a program
SVG = b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'


def _upload(name, data, content_type="application/octet-stream"):
    return SimpleUploadedFile(name, data, content_type=content_type)


def _png(size=(8, 8), exif=False):
    img = Image.new("RGB", size, (200, 10, 10))
    buf = io.BytesIO()
    if exif:
        ex = Image.Exif()
        ex[0x010F] = "SecretCameraMaker"
        ex[0x013B] = "Owner Name"
        img.save(buf, format="PNG", exif=ex)
    else:
        img.save(buf, format="PNG")
    return buf.getvalue()


def _jpeg(exif=True, orientation=None):
    img = Image.new("RGB", (16, 8), (10, 200, 10))
    buf = io.BytesIO()
    ex = Image.Exif()
    if exif:
        ex[0x010F] = "SecretCameraMaker"
        ex[0x013B] = "Owner Name"
    if orientation:
        ex[0x0112] = orientation
    img.save(buf, format="JPEG", exif=ex)
    return buf.getvalue()


# ── real type must match the extension ───────────────────────────────────────

@pytest.mark.parametrize("name,data", [
    ("cv.pdf", HTML), ("cv.pdf", EXE), ("cv.png", HTML), ("photo.jpg", EXE), ("cv.docx", HTML),
])
def test_a_file_that_is_not_what_its_extension_says_is_refused(name, data):
    ok, error = upload_validator.validate(_upload(name, data))
    assert not ok and "does not match" in error


def test_a_genuine_pdf_and_png_pass():
    assert upload_validator.validate(_upload("cv.pdf", PDF))[0]
    assert upload_validator.validate(_upload("p.png", _png()))[0]


@pytest.mark.parametrize("name", ["logo.svg", "logo.SVG", "evil.html", "run.exe", "page.php", "x.svgz"])
def test_dangerous_extensions_are_refused(name):
    assert not upload_validator.validate(_upload(name, SVG))[0]


# ── names ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name", ["../../etc/passwd.pdf", "a/b.pdf", "a\\b.pdf", "cv\x00.exe.pdf", "..pdf"])
def test_traversal_and_null_byte_names_never_reach_the_file_system(name):
    """Django already cuts directories off an uploaded name; the validator refuses what is left that is unsafe, and
    anything it accepts is stored under a random name with no path part."""
    f = _upload(name, PDF)
    ok, _error = upload_validator.validate(f)
    if ok:
        assert f.name.endswith(".pdf") and len(f.name) == 36 and os.path.basename(f.name) == f.name
        assert "\x00" not in f.name and ".." not in f.name


def test_a_null_byte_in_the_name_is_refused():
    assert not upload_validator.validate(_upload("cv\x00.pdf", PDF))[0]


@pytest.mark.parametrize("name", ["CON.pdf", "nul.pdf", "AUX.pdf", "cv.exe.pdf", "my cv (final).PDF", "résumé.pdf",
                                  "a" * 300 + ".pdf"])
def test_accepted_files_are_stored_under_a_random_name(name):
    f = _upload(name, PDF)
    ok, error = upload_validator.validate(f)
    assert ok, error
    stored = f.name
    assert stored.endswith(".pdf") and len(stored) == 36  # 32 hex characters plus ".pdf"
    assert stored[:-4].isalnum() and stored[:-4].lower() == stored[:-4]
    assert os.path.basename(stored) == stored


def test_random_names_do_not_repeat_and_keep_only_a_short_extension():
    assert random_upload_name("a.pdf") != random_upload_name("a.pdf")
    assert random_upload_name("noext") and "." not in random_upload_name("noext")
    assert "." not in random_upload_name("x." + "z" * 40)


# ── images: SVG, bombs, EXIF ─────────────────────────────────────────────────

def test_svg_is_refused_even_when_named_png():
    data, ext, error = sanitize_image(io.BytesIO(SVG))
    assert data is None and "SVG" in error


def test_a_png_that_is_really_html_is_not_an_image():
    data, ext, error = sanitize_image(io.BytesIO(HTML))
    assert data is None and error


def test_a_huge_image_is_refused_from_its_header_without_decoding():
    big = _png(size=(6000, 6000))  # 36 megapixels, compresses to a few KB
    assert len(big) < 1_000_000
    data, ext, error = sanitize_image(io.BytesIO(big), max_pixels=25_000_000)
    assert data is None and "too large" in error.lower()


def test_an_image_within_the_pixel_limit_passes():
    data, ext, error = sanitize_image(io.BytesIO(_png(size=(100, 100))))
    assert error is None and ext == ".png" and Image.open(io.BytesIO(data)).size == (100, 100)


def test_exif_is_removed_and_the_picture_stays_upright():
    raw = _jpeg(exif=True, orientation=6)  # 16x8 stored, meant to be shown rotated to 8x16
    assert len(Image.open(io.BytesIO(raw)).getexif()) > 0
    data, ext, error = sanitize_image(io.BytesIO(raw))
    assert error is None and ext == ".jpg"
    cleaned = Image.open(io.BytesIO(data))
    assert len(cleaned.getexif()) == 0
    assert b"SecretCameraMaker" not in data and b"Owner Name" not in data
    assert cleaned.size == (8, 16)


def test_png_text_and_exif_chunks_are_removed():
    data, ext, error = sanitize_image(io.BytesIO(_png(exif=True)))
    assert error is None
    assert b"SecretCameraMaker" not in data and len(Image.open(io.BytesIO(data)).getexif()) == 0


# ── endpoints ─────────────────────────────────────────────────────────────────

@pytest.fixture
def candidate(db):
    u = User.objects.create_user(email="p11-up@example.test", password=None, role="jobseeker")
    c = APIClient()
    c.force_authenticate(u)
    return u, c


@pytest.fixture(autouse=True)
def _media(tmp_path, settings):
    settings.MEDIA_ROOT = str(tmp_path / "media")


def _avatar_post(client, name, data, content_type="image/png"):
    return client.post("/api/v1/users/me/avatar/", {"avatar": _upload(name, data, content_type)}, format="multipart")


def test_avatar_svg_is_refused_even_with_an_image_content_type(candidate):
    _u, c = candidate
    r = _avatar_post(c, "me.png", SVG, "image/png")
    assert r.status_code == 400
    r = _avatar_post(c, "me.svg", SVG, "image/svg+xml")
    assert r.status_code == 400


def test_avatar_html_with_an_image_content_type_is_refused(candidate):
    _u, c = candidate
    assert _avatar_post(c, "me.jpg", HTML, "image/jpeg").status_code == 400


def test_avatar_bomb_is_refused(candidate):
    _u, c = candidate
    assert _avatar_post(c, "me.png", _png(size=(6000, 6000))).status_code == 400


def test_avatar_is_stored_under_a_random_name_without_exif(candidate):
    u, c = candidate
    r = _avatar_post(c, "../../CON.png", _jpeg(exif=True) if False else _png(exif=True))
    assert r.status_code == 200, r.content[:300]
    u.refresh_from_db()
    stored = u.avatar.name
    assert stored.startswith(f"avatars/{u.uuid}/")
    leaf = stored.rsplit("/", 1)[-1]
    assert "CON" not in leaf and ".." not in stored and len(leaf) == 36
    with u.avatar.open("rb") as fh:
        raw = fh.read()
    assert b"SecretCameraMaker" not in raw and len(Image.open(io.BytesIO(raw)).getexif()) == 0


@pytest.fixture
def staff(db):
    u = User.objects.create_user(email="p11-media-admin@example.test", password=None, role="admin")
    c = APIClient()
    c.force_authenticate(u)
    return c


def _media_post(client, name, data, content_type="image/png"):
    return client.post("/api/v1/admin-api/media/", {"file": _upload(name, data, content_type)}, format="multipart")


def test_media_library_refuses_svg_html_and_exe(staff):
    for name, data, ctype in (("a.svg", SVG, "image/svg+xml"), ("a.png", SVG, "image/png"),
                              ("a.png", HTML, "image/png"), ("a.pdf", HTML, "application/pdf"),
                              ("a.exe", EXE, "application/x-msdownload"), ("a.html", HTML, "text/html")):
        assert _media_post(staff, name, data, ctype).status_code == 400, name


def test_media_library_stores_clean_images_under_random_names(staff):
    r = _media_post(staff, "../../Holiday photo.png", _png(exif=True))
    assert r.status_code == 201, r.content[:300]
    from apps.core.models import Media

    m = Media.objects.get()
    leaf = m.file.name.rsplit("/", 1)[-1]
    assert len(leaf) == 36 and "Holiday" not in m.file.name and ".." not in m.file.name
    assert m.mime_type == "image/png" and m.filename == "Holiday photo.png"
    with m.file.open("rb") as fh:
        assert b"SecretCameraMaker" not in fh.read()


def test_media_library_takes_the_mime_type_from_the_content_not_the_client(staff):
    r = _media_post(staff, "p.png", _png(), content_type="text/html")
    assert r.status_code == 201
    from apps.core.models import Media

    assert Media.objects.get().mime_type == "image/png"


def test_csv_import_refuses_files_over_the_size_limit(staff, settings):
    settings.MAX_UPLOAD_SIZE = 100
    big = _upload("jobs.csv", b"title,company\n" + b"x,y\n" * 100, "text/csv")
    r = staff.post("/api/v1/admin-api/csv-import/", {"file": big}, format="multipart")
    assert r.status_code == 400 and "too large" in r.content.decode()


def test_company_claim_document_and_cv_validators_rename_files():
    f = _upload("proof document.PDF", PDF)
    assert upload_validator.validate(f)[0] and len(f.name) == 36


# ── private files are not under a public media path ──────────────────────────

@pytest.mark.xfail(strict=True, reason=(
    "OPEN GAP: CVs (CareerProfile.cv_file 'cvs/', JobApplication.cv_snapshot 'application_cvs/') and claim "
    "documents are stored under MEDIA_ROOT, which nginx serves to everybody (see EXPORT_ROOT comment in base.py). "
    "A leaked URL opens the file. Fixing it needs a field-level private storage on those FileFields, which is a "
    "migration, so it is not done here. Interim: deny /media/cvs/, /media/application_cvs/ and "
    "/media/company_claim_documents/ in nginx."))
def test_cvs_and_evidence_are_stored_outside_the_public_media_root():
    from apps.career.models import CareerProfile
    from apps.employers.models import JobApplication
    from apps.jobs.models import CompanyClaim

    media_root = os.path.realpath(settings.MEDIA_ROOT)
    for field in (CareerProfile._meta.get_field("cv_file"), JobApplication._meta.get_field("cv_snapshot"),
                  CompanyClaim._meta.get_field("document")):
        location = os.path.realpath(field.storage.location)
        assert not (location == media_root or location.startswith(media_root + os.sep)), field.name

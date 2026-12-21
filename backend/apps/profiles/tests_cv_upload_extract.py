"""Regression: a real PDF CV uploads (the serializer called CVParser.extract_text on the class, not an instance).

Every upload failed with 400 "extract_text() missing 1 required positional argument: 'file'".
Found by the Playwright seeker journey (journey 1, CV upload step).
"""
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework.test import APIClient

CV_PDF = Path(__file__).resolve().parents[3] / "frontend" / "e2e" / "fixtures" / "cv.pdf"


@pytest.mark.django_db
@override_settings(CLAMAV_FAIL_CLOSED=False)
def test_a_real_pdf_cv_uploads(django_user_model):
    if not CV_PDF.exists():
        pytest.skip("frontend/e2e/fixtures/cv.pdf not in this checkout")
    user = django_user_model.objects.create_user(email="cv-upload@example.test", password=None, role="jobseeker")
    c = APIClient()
    c.force_authenticate(user)
    upload = SimpleUploadedFile("cv.pdf", CV_PDF.read_bytes(), content_type="application/pdf")
    # Test settings have no AI provider; the serializer then keeps the local parse.
    r = c.post("/api/v1/profile/profile/upload_cv/", {"cv_file": upload}, format="multipart")
    assert r.status_code < 400, r.content[:400]
    assert b"missing 1 required positional argument" not in r.content

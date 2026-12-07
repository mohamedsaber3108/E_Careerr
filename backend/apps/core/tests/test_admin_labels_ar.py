"""Every model in the Django admin has an Arabic name, and the Arabic catalogue is compiled and loaded."""
import re
from pathlib import Path

from django.conf import settings
from django.contrib import admin
from django.utils import translation

from apps.core.admin_labels_ar import MODEL_LABELS_AR
from config.urls import urlpatterns  # noqa: F401  (importing it runs upgrade_admin_site and loads every admin.py)


def test_every_registered_model_has_an_arabic_label():
    missing = sorted(m._meta.label for m in admin.site._registry if not MODEL_LABELS_AR.get(m._meta.label))
    assert not missing, f"Add these to apps/core/admin_labels_ar.py: {missing}"


def test_arabic_labels_are_arabic_text():
    bad = [k for k, v in MODEL_LABELS_AR.items() if not re.search(r"[\u0600-\u06FF]", v)]
    assert not bad, bad


def test_arabic_catalogue_is_compiled_and_translates_unfold_strings():
    root = Path(settings.BASE_DIR) / "locale" / "ar" / "LC_MESSAGES"
    assert (root / "django.po").exists() and (root / "django.mo").exists()
    with translation.override("ar"):
        for msgid in ("Reset filters", "Return to site", "Two-step sign-in", "Save your recovery codes"):
            assert translation.gettext(msgid) != msgid, msgid

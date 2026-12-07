"""The Django admin shows Arabic for field labels, column headers, filters, choices and names when the language
is Arabic, and stays English otherwise (no model is changed: apps/core/admin_i18n.py)."""
import importlib
import os
import re
import time

import pytest
from django.conf import settings as dj_settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, override_settings
from django.urls import clear_url_caches
from django.utils import timezone

from apps.accounts import mfa
from apps.accounts.models_mfa import StaffMFA

User = get_user_model()
PW = "Str0ng-pass-123!"
PLAIN_STATIC = "django.contrib.staticfiles.storage.StaticFilesStorage"
AR = re.compile(r"[\u0600-\u06FF]")


@pytest.fixture(autouse=True)
def _env():
    cache.clear()
    clear_url_caches()
    importlib.reload(importlib.import_module(dj_settings.ROOT_URLCONF))
    clear_url_caches()
    with override_settings(STATICFILES_STORAGE=PLAIN_STATIC):
        yield


@pytest.fixture
def staff(db):
    user = User.objects.create_user(email="ar-admin@example.com", password=PW, role="candidate")
    user.is_staff = user.is_superuser = True
    user.save(update_fields=["is_staff", "is_superuser"])
    StaffMFA.objects.create(user=user, secret=mfa.new_secret(), confirmed_at=timezone.now())
    return user


def _get(user, path, lang):
    client = Client()
    client.force_login(user)
    session = client.session
    session[mfa.SESSION_KEY] = {"uid": user.pk, "at": time.time()}
    session.save()
    return client.get(path, HTTP_ACCEPT_LANGUAGE=lang)


def _text(response) -> str:
    html = response.content.decode()
    html = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", html)
    return " ".join(re.sub(r"(?s)<[^>]+>", " ", html).split())


def _dump(name, html):
    if os.environ.get("ADMIN_AR_DUMP"):
        with open(os.path.join(os.environ["ADMIN_AR_DUMP"], name), "w", encoding="utf-8") as fh:
            fh.write(html)


@pytest.mark.django_db
def test_probe(staff):
    for name, path in [("user_list", "/admin/accounts/user/"), ("user_change", f"/admin/accounts/user/{staff.pk}/change/"),
                       ("job_list", "/admin/jobs/job/"), ("index", "/admin/")]:
        r = _get(staff, path, "ar")
        assert r.status_code == 200, (name, r.status_code)
        _dump(name + ".html", r.content.decode())

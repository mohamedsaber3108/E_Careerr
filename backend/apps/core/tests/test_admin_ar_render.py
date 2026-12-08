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
    html = re.sub(r"(?is)<option[^>]*>[^<]*Can (?:add|change|delete|view) [^<]*</option>", " ", html)  # stored permission names
    return " ".join(re.sub(r"(?s)<[^>]+>", " ", html).split())


def _dump(name, html):
    if os.environ.get("ADMIN_AR_DUMP"):
        with open(os.path.join(os.environ["ADMIN_AR_DUMP"], name), "w", encoding="utf-8") as fh:
            fh.write(html)


@pytest.fixture
def seeker(db):
    return User.objects.create_user(email="banned-seeker@example.com", password=PW, role="job_seeker", status="banned")


def _words(text, words):
    return [w for w in words if re.search(rf"(?<![\w@.-]){re.escape(w)}(?![\w@.-])", text)]


# English text that must be gone in Arabic and that is shown in English.
USER_LIST_EN = ["Is deleted", "Email", "Role", "Status", "Banned", "Job seeker", "Accounts", "Users",
                "USAM Jobs Admin", "Date joined", "By role", "By status", "Admin roles"]


@pytest.mark.django_db
def test_user_changelist_is_arabic(staff, seeker):
    r = _get(staff, "/admin/accounts/user/", "ar")
    assert r.status_code == 200
    _dump("user_list.html", r.content.decode())
    text = _text(r)
    for ar in ("البريد الإلكتروني", "الدور", "الحالة", "محظور", "باحث عن عمل", "الحسابات", "المستخدمون",
               "محذوف", "تاريخ الانضمام", "حسب الدور", "حسب الحالة", "أدوار الإدارة"):
        assert ar in text, ar
    assert not _words(text, USER_LIST_EN), _words(text, USER_LIST_EN)


@pytest.mark.django_db
def test_user_change_form_is_arabic(staff):
    r = _get(staff, f"/admin/accounts/user/{staff.pk}/change/", "ar")
    assert r.status_code == 200
    _dump("user_change.html", r.content.decode())
    text = _text(r)
    for ar in ("البريد الإلكتروني", "الاسم الأول", "اسم العائلة", "الدور والحالة", "الطوابع الزمنية", "حذف مبدئي",
               "محذوف", "تاريخ الحذف", "الهوية", "باحث عن عمل", "الصلاحيات"):
        assert ar in text, ar
    english = ["Email", "First name", "Last name", "Role", "Identity", "Soft delete", "Timestamps", "Is deleted",
               "Deleted at", "Role & status", "Permissions", "Accounts", "Job seeker", "Employer"]
    assert not _words(text, english), _words(text, english)


@pytest.mark.django_db
def test_job_changelist_is_arabic(staff):
    r = _get(staff, "/admin/jobs/job/", "ar")
    assert r.status_code == 200
    _dump("job_list.html", r.content.decode())
    text = _text(r)
    for ar in ("الوظائف", "حسب الحالة", "الكل", "نشط"):
        assert ar in text, ar
    english = ["By status", "Active", "Archived", "Remote", "On-site", "Hybrid", "USAM Jobs Admin"]
    assert not _words(text, english), _words(text, english)


@pytest.mark.django_db
def test_dashboard_is_arabic(staff):
    r = _get(staff, "/admin/", "ar")
    assert r.status_code == 200
    _dump("index.html", r.content.decode())
    text = _text(r)
    assert "لوحة المؤشرات" in text and "الحسابات" in text
    english = ["Accounts", "Dashboard", "Development", "USAM Jobs Admin", "Users"]
    assert not _words(text, english), _words(text, english)


@pytest.mark.django_db
def test_english_stays_english(staff, seeker):
    r = _get(staff, "/admin/accounts/user/", "en")
    assert r.status_code == 200
    text = _text(r).replace("العربيّة", "")
    for en in ("Email", "Role", "Status", "Accounts", "Banned", "By role"):
        assert en in text, en
    assert "job seeker" in text.lower()
    assert not AR.search(text), AR.search(text).group(0)
    form = _text(_get(staff, f"/admin/accounts/user/{staff.pk}/change/", "en")).replace("العربيّة", "")
    assert "soft delete" in form.lower() and "timestamps" in form.lower() and not AR.search(form)



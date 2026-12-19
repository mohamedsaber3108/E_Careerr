"""AUDIT 12.6: limits cannot be got around.

1. A throttled route is reached the same way however the URL or method is dressed up: wrong case, double or extra
   slash, encoded slash, a missing slash, a method-override header or parameter. Either the request never reaches
   the view (404 or redirect) or it lands in the SAME limit bucket.
2. A batch request counts every item, and the batch size is capped.
3. Limit keys carry the user (or the client address), so one user or company never uses up another's allowance.

Rates are squeezed to 3 a minute so each case needs only a few requests."""
import csv
import io
import itertools
import uuid
from contextlib import ExitStack
from unittest.mock import patch

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import get_resolver
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

pytestmark = pytest.mark.django_db
User = get_user_model()
RATE = "3/min"
LIMIT = 3


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()
    yield
    cache.clear()


def _user(role="jobseeker", **kw):
    return User.objects.create_user(email=f"u{uuid.uuid4().hex[:8]}@limit.test", password="Pass1234!", role=role, **kw)


def _client(user=None):
    c = APIClient()
    if user is not None:
        c.force_authenticate(user)
    return c


def _tight(stack: ExitStack, scopes=(), classes=()):
    """Allow only LIMIT requests a minute on these scopes and throttle classes."""
    stack.enter_context(patch.dict(SimpleRateThrottle.THROTTLE_RATES, {s: RATE for s in scopes}))
    for cls in classes:
        stack.enter_context(patch.object(cls, "rate", None, create=True))
        stack.enter_context(patch.object(cls, "get_rate", lambda self: RATE))


# ── the throttled routes ────────────────────────────────────────────────────────────────────────
def _throttled_routes():
    from apps.accounts.extension_connect import ConnectCodeThrottle, ConnectExchangeThrottle
    from apps.accounts.extension_tokens import ExtensionToken
    from apps.accounts.views import AuthRateThrottle
    from apps.core.export_views import ExportRateThrottle
    from apps.jobs.views import ExtensionConfirmThrottle
    from apps.payments.mpgs_views import MpgsSessionThrottle
    from apps.rashid.views import MessageRateThrottle

    def anon(): return _client()
    def seeker(): return _client(_user())
    def admin(): return _client(_user("admin", is_staff=True))

    def ext():
        user = _user()
        _, raw = ExtensionToken.create_token(user, "t")
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"ExtToken {raw}")
        return c

    return [
        # id, method, path, client factory, body, scopes, classes
        ("register", "post", "/api/v1/auth/register/", anon, {}, ["auth"], []),
        ("login", "post", "/api/v1/auth/login/", anon, {}, ["auth"], []),
        ("password-reset", "post", "/api/v1/auth/password/reset/", anon, {}, ["auth"], []),
        ("connect-exchange", "post", "/api/v1/auth/extension-connect/exchange/", anon, {"code": "x"}, [], [ConnectExchangeThrottle]),
        ("connect-code", "post", "/api/v1/auth/extension-connect/code/", seeker, {}, [], [ConnectCodeThrottle]),
        ("extension-confirm", "post", "/api/v1/jobs/apply-clicks/confirm/", ext, {"host": "x.example"}, [], [ExtensionConfirmThrottle]),
        ("analytics-events", "post", "/api/v1/analytics/events/", anon, {"events": [{"name": "cv_uploaded"}]}, ["analytics_events"], []),
        ("rashid-conversations", "post", "/api/v1/rashid/conversations/", seeker, {}, [], [MessageRateThrottle]),
        ("admin-export", "post", "/api/v1/admin-api/exports/", admin, {}, [], [ExportRateThrottle]),
    ]


ROUTES = _throttled_routes()
IDS = [r[0] for r in ROUTES]


def _send(client, method, path, body=None, **extra):
    return getattr(client, method)(path, body or {}, format="json", **extra)


def _reached(resp):
    """The view ran: not a 404 or a redirect from URL routing."""
    return resp.status_code not in (301, 302, 308, 404)


@pytest.mark.parametrize("rid,method,path,who,body,scopes,classes", ROUTES, ids=IDS)
def test_route_limit_holds_against_every_url_and_method_trick(rid, method, path, who, body, scopes, classes):
    client = who()
    with ExitStack() as stack:
        _tight(stack, scopes, classes)
        # Variants that DO reach the view must spend the same allowance as the plain request.
        reaching = [
            ("plain", path, {}),
            ("encoded slash", path.replace("/api/v1/", "/api%2Fv1/"), {}),
            ("override header GET", path, {"HTTP_X_HTTP_METHOD_OVERRIDE": "GET"}),
            ("override header DELETE", path, {"HTTP_X_HTTP_METHOD_OVERRIDE": "DELETE"}),
            ("override param", path + "?_method=GET", {}),
        ]
        answers = []
        for name, p, extra in reaching:
            resp = _send(client, method, p, body, **extra)
            answers.append((name, resp.status_code))
        assert answers[0][1] != 405, answers
        passed = [n for n, s in answers if s != 429]
        assert len(passed) == LIMIT, f"{rid}: exactly {LIMIT} of the variants may pass, got {answers}"
        assert all(s != 405 for _, s in answers), f"a method override changed the method: {answers}"
        assert all(s == 429 for n, s in answers if n not in passed)
        assert _send(client, method, path, body).status_code == 429  # and the plain request is limited too

        # Variants that never reach the view cannot bypass anything: they are not served at all.
        cache.clear()
        for name, p in [
            ("upper case", path.replace("/api/v1", "/API/V1")),
            ("mixed case", path.replace("/api/v1/", "/Api/V1/")),
            ("double slash", path.replace("/api/v1/", "/api//v1/")),
            ("extra trailing slash", path + "/"),
            ("trailing dot segment", path + "."),
            ("dot segment", path.replace("/api/v1/", "/api/./v1/")),
        ]:
            resp = _send(client, method, p, body)
            assert resp.status_code in (301, 308, 404), f"{rid} {name}: {resp.status_code} served a view"
        # Without the final slash APPEND_SLASH sends a redirect and never runs the view.
        resp = _send(client, method, path.rstrip("/"), body)
        assert resp.status_code in (301, 308, 404)


def test_no_method_override_exists_in_the_stack():
    names = " ".join(settings.MIDDLEWARE).lower()
    assert "override" not in names and "methodoverride" not in names and "x-http-method" not in names
    from rest_framework.settings import api_settings

    assert not any("override" in str(c).lower() for c in api_settings.DEFAULT_AUTHENTICATION_CLASSES)


def test_a_get_with_an_override_header_or_parameter_never_becomes_a_delete():
    from apps.accounts.extension_tokens import ExtensionToken

    user = _user()
    token, _ = ExtensionToken.create_token(user, "keep")
    c = _client(user)
    url = f"/api/v1/auth/extension-tokens/{token.pk}/revoke/"
    for extra in ({"HTTP_X_HTTP_METHOD_OVERRIDE": "DELETE"}, {"HTTP_X_METHOD_OVERRIDE": "DELETE"}, {"HTTP_X_HTTP_METHOD": "DELETE"}):
        assert c.get(url, **extra).status_code == 405
    assert c.get(url + "?_method=DELETE").status_code == 405
    assert c.post(url, {"_method": "DELETE"}, format="json").status_code == 405
    token.refresh_from_db()
    assert token.is_active is True


def test_protected_admin_routes_are_not_reachable_without_login_by_any_url_form():
    from apps.core.tests.test_route_permissions import ADMIN_API

    anon = _client()
    forms = [
        lambda p: p.replace("/api/v1/", "/api%2Fv1/"),
        lambda p: p.replace("/api/v1/", "/api//v1/"),
        lambda p: p.replace("/api/v1", "/API/V1"),
        lambda p: p + "/",
        lambda p: p.rstrip("/"),
        lambda p: p + "?_method=GET",
    ]
    for path in ADMIN_API:
        for form in forms:
            for method in ("get", "post"):
                code = getattr(anon, method)(form(path), {}, format="json").status_code
                assert code not in range(200, 300), f"{method} {form(path)} answered {code} without a login"
        override = anon.get(path, HTTP_X_HTTP_METHOD_OVERRIDE="POST").status_code
        assert override not in range(200, 300)


# ── completeness: every route with its own limit is in the table above ─────────────────────────
def _routes_with_custom_throttles():
    from rest_framework.settings import api_settings

    default = [c.__name__ for c in api_settings.DEFAULT_THROTTLE_CLASSES]
    found = {}

    def walk(patterns, prefix=""):
        for p in patterns:
            route = prefix + str(p.pattern)
            if hasattr(p, "url_patterns"):
                walk(p.url_patterns, route)
                continue
            cls = getattr(p.callback, "cls", None) or getattr(p.callback, "view_class", None)
            names = [c.__name__ for c in getattr(cls, "throttle_classes", [])] if cls else []
            if names and names != default:
                found[route] = (cls.__name__, names)

    walk(get_resolver().url_patterns)
    return found


# Routes with their own throttle that this file does not exercise, each with the reason.
NOT_COVERED_HERE = {
    "legal": "public read-only legal pages (120 a minute); scoped by address, nothing to bypass",
    "mfa": "uses AuthRateThrottle, same class as register and login (covered)",
    "mpgs": "payment session, behind the checkout switch (off) and PAYMENTS_ENABLED",
    "cms": "admin CMS preview with throttle_classes = [] by design (staff only)",
    "contact": "public contact form, 5 an hour per address (ContactThrottle); the 429 is tested in tests_contact.py",
    "interviews": "websocket-style burst scope on the interview API (covered by its own tests)",
    "json-resume": "per-user JSON Resume import preview (20 a minute, JsonResumePreviewThrottle); keyed on the "
                   "signed-in user, the 429 is tested in apps/resume/tests_json_resume.py",
}


def test_every_custom_throttled_route_is_covered_or_explained():
    """Compared by throttle class: a route whose limit classes are all exercised above is covered."""
    covered = {c.__name__ for r in ROUTES for c in r[6]} | {"AuthRateThrottle", "ScopedRateThrottle"}
    gaps = []
    for route, (cls_name, throttles) in sorted(_routes_with_custom_throttles().items()):
        if set(throttles) <= covered:
            continue
        if any(word in route or word in cls_name.lower() or any(word in t.lower() for t in throttles)
               for word in NOT_COVERED_HERE):
            continue
        gaps.append((route, cls_name, throttles))
    assert not gaps, f"routes with their own limit that no bypass test covers: {gaps}"


# ── the client address cannot be chosen by the caller ────────────────────────────────────────────
def test_spoofed_forwarded_for_does_not_give_a_new_anonymous_bucket():
    from apps.accounts.views import AuthRateThrottle

    assert settings.REST_FRAMEWORK.get("NUM_PROXIES") is not None, "NUM_PROXIES must be set"
    client = _client()
    with ExitStack() as stack:
        _tight(stack, ["auth"])
        codes = []
        for i in range(LIMIT + 3):
            # The caller invents the left part; the proxy adds the real address on the right.
            codes.append(client.post("/api/v1/auth/login/", {}, format="json",
                                     HTTP_X_FORWARDED_FOR=f"198.51.100.{i}, 192.0.2.7").status_code)
        assert codes[LIMIT:] == [429] * 3, codes
        other = client.post("/api/v1/auth/login/", {}, format="json", HTTP_X_FORWARDED_FOR="198.51.100.1, 192.0.2.99")
        assert other.status_code != 429  # a different real address has its own bucket
    assert AuthRateThrottle.scope == "auth"


def test_a_valid_login_token_does_not_lift_the_sign_in_limit():
    """Credential stuffing with a free account's token attached is still counted."""
    client = _client(_user())
    with ExitStack() as stack:
        _tight(stack, ["auth"])
        codes = [client.post("/api/v1/auth/login/", {"email": "a@b.c", "password": "x"}, format="json").status_code
                 for _ in range(LIMIT + 2)]
    assert codes[LIMIT:] == [429, 429], codes


# ── batches count per item and are capped ────────────────────────────────────────────────────────
def _events(n):
    return {"events": [{"name": "cv_uploaded"} for _ in range(n)]}


def _consent(client):
    pass


def test_analytics_batch_items_count_against_the_limit():
    client = _client()
    with ExitStack() as stack:
        _tight(stack, ["analytics_events"])
        stack.enter_context(patch.dict(SimpleRateThrottle.THROTTLE_RATES, {"analytics_events": "10/min"}))
        first = client.post("/api/v1/analytics/events/", _events(8), format="json")
        assert first.status_code in (200, 204)  # 8 events = 8 hits
        second = client.post("/api/v1/analytics/events/", _events(8), format="json")
        assert second.status_code == 429 and second.has_header("Retry-After")  # 16 hits against 10 a minute
        small = client.post("/api/v1/analytics/events/", _events(1), format="json")
        assert small.status_code in (200, 204, 429)


def test_analytics_batch_size_is_capped():
    from apps.analytics.taxonomy import MAX_BATCH

    client = _client()
    assert client.post("/api/v1/analytics/events/", _events(MAX_BATCH + 1), format="json").status_code == 400
    assert client.post("/api/v1/analytics/events/", _events(MAX_BATCH), format="json").status_code in (200, 204)
    assert client.post("/api/v1/analytics/events/", {"events": []}, format="json").status_code == 400


def test_one_request_cannot_pay_for_a_whole_batch_with_a_single_hit():
    """Direct check of the helper: n items cost n hits under the caller's own key."""
    from apps.core.throttle_cost import charge_extra
    from apps.analytics.views_events import EventIngestView
    from rest_framework.test import APIRequestFactory

    request = APIRequestFactory().post("/x/")
    request.user = _user()
    view = EventIngestView()
    view.request = request
    with ExitStack() as stack:
        stack.enter_context(patch.dict(SimpleRateThrottle.THROTTLE_RATES, {"analytics_events": "5/min"}))
        assert charge_extra(request, view, 4) is None  # 5 in all with the request itself
        assert charge_extra(request, view, 1) is None
        assert charge_extra(request, view, 1) is not None
        assert charge_extra(request, view, 0) is None


def test_notification_bulk_update_is_capped_at_100_ids():
    c = _client(_user())
    ids = list(range(1, 102))
    assert c.post("/api/v1/notifications/notifications/bulk-update/", {"notification_ids": ids, "status": "read"}, format="json").status_code == 400
    r = c.post("/api/v1/notifications/notifications/bulk-update/", {"notification_ids": ids[:100], "status": "read"}, format="json")
    assert r.status_code == 200
    assert c.post("/api/v1/notifications/notifications/bulk-update/", {"notification_ids": [], "status": "read"}, format="json").status_code == 400


def _csv_file(rows):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["title", "company", "location", "description"])
    for i in range(rows):
        writer.writerow([f"Job {i}", "Acme", "Cairo", "d"])
    return SimpleUploadedFile("jobs.csv", out.getvalue().encode(), content_type="text/csv")


def test_csv_import_caps_rows_and_size_before_writing_anything():
    from apps.core.admin_api_views import CSV_IMPORT_MAX_BYTES, CSV_IMPORT_MAX_ROWS
    from apps.jobs.models import Job

    admin = _client(_user("admin", is_staff=True))
    url = "/api/v1/admin-api/csv-import/"
    r = admin.post(url, {"file": _csv_file(CSV_IMPORT_MAX_ROWS + 1)}, format="multipart")
    assert r.status_code == 400 and "Too many rows" in str(r.json())
    assert Job.objects.count() == 0  # nothing was written
    big = SimpleUploadedFile("big.csv", b"title\n" + b"a" * (CSV_IMPORT_MAX_BYTES + 10), content_type="text/csv")
    assert admin.post(url, {"file": big}, format="multipart").status_code == 400
    ok = admin.post(url, {"file": _csv_file(3)}, format="multipart")
    assert ok.status_code == 200, ok.json()


def test_ranking_request_names_at_most_100_candidates():
    from apps.employers.serializers import EmployerRankingRequestSerializer

    ok = EmployerRankingRequestSerializer(data={"job_id": 1, "candidate_ids": list(range(100))})
    assert ok.is_valid(), ok.errors
    too_many = EmployerRankingRequestSerializer(data={"job_id": 1, "candidate_ids": list(range(101))})
    assert not too_many.is_valid() and "candidate_ids" in too_many.errors


# ── keys do not leak between users or companies ─────────────────────────────────────────────────
def test_user_limits_are_per_user():
    from apps.accounts.extension_connect import ConnectCodeThrottle

    a, b = _client(_user()), _client(_user())
    with ExitStack() as stack:
        _tight(stack, [], [ConnectCodeThrottle])
        assert [a.post("/api/v1/auth/extension-connect/code/").status_code for _ in range(LIMIT + 1)][-1] == 429
        assert b.post("/api/v1/auth/extension-connect/code/").status_code == 200  # b has a full allowance


def test_the_limit_key_carries_the_user_id_and_the_address_not_the_other_way_round():
    from rest_framework.test import APIRequestFactory

    from apps.accounts.extension_connect import ConnectCodeThrottle
    from apps.accounts.views import AuthRateThrottle
    from apps.jobs.views import ExtensionConfirmThrottle

    u1, u2 = _user(), _user()
    for cls in (ConnectCodeThrottle, ExtensionConfirmThrottle):
        keys = []
        for u in (u1, u2):
            req = APIRequestFactory().post("/x/")
            req.user = u
            t = cls()
            keys.append(t.get_cache_key(req, None))
        assert keys[0] != keys[1] and str(u1.pk) in keys[0] and str(u2.pk) in keys[1], cls
    # the sign-in limit is per address, whoever signs in
    r1, r2 = APIRequestFactory().post("/x/", REMOTE_ADDR="192.0.2.1"), APIRequestFactory().post("/x/", REMOTE_ADDR="192.0.2.2")
    r1.user, r2.user = u1, u2
    t = AuthRateThrottle()
    assert t.get_cache_key(r1, None) != t.get_cache_key(r2, None)
    r2b = APIRequestFactory().post("/x/", REMOTE_ADDR="192.0.2.1")
    r2b.user = u2
    assert t.get_cache_key(r1, None) == t.get_cache_key(r2b, None)


def test_plan_allowances_are_per_company_and_per_user():
    from apps.jobs.models import Company
    from apps.payments import entitlements as ent
    from apps.payments.models import Feature
    from apps.payments.tests.gating_support import seed_catalogue, switch

    seed_catalogue()
    switch(True)  # counting only happens while enforcement is on
    c1 = Company.objects.create(name="Co One", slug="co-one-limit")
    c2 = Company.objects.create(name="Co Two", slug="co-two-limit")
    u1, u2 = _user(), _user()

    def first_usable(subject):
        for feature in Feature.objects.filter(type="limit", period="month", is_active=True).exclude(key__in=list(ent.GATEWAY_CHARGED)):
            try:
                ent.consume(subject, feature.key, 1)
                return feature.key
            except Exception:
                continue
        return None

    company_key = first_usable(ent.subject_of(c1))
    assert company_key, "no monthly limit feature a company can use in the seed"
    assert ent.used(ent.subject_of(c1), company_key) == 1
    assert ent.used(ent.subject_of(c2), company_key) == 0  # another company's allowance is untouched
    assert ent.used(ent.subject_of(u1), company_key) == 0  # and so is a user's
    user_key = first_usable(ent.subject_of(u1))
    assert user_key, "no monthly limit feature a user can use in the seed"
    assert ent.used(ent.subject_of(u1), user_key) == 1
    assert ent.used(ent.subject_of(u2), user_key) == 0  # another user's allowance is untouched
    assert ent.used(ent.subject_of(c1), user_key) == (1 if user_key == company_key else 0)  # never merged with a company's


# ── production states how many proxies sit in front of Django ────────────────────────────────────
def _production_proxies(value):
    import os
    import pathlib
    import subprocess
    import sys

    from cryptography.fernet import Fernet

    env = {**os.environ, "DJANGO_SETTINGS_MODULE": "config.settings.production",
           "SECRET_KEY": "x-test-secret-key-for-import-only-1234567890", "DATABASE_URL": "sqlite:///tmp.db",
           "ALLOWED_HOSTS": "example.com",
           "FIELD_ENCRYPTION_KEY": Fernet.generate_key().decode()}
    env.pop("NUM_PROXIES", None)
    if value is not None:
        env["NUM_PROXIES"] = value
    code = "from django.conf import settings; print(settings.REST_FRAMEWORK['NUM_PROXIES'])"
    backend = pathlib.Path(__file__).resolve().parents[2]
    return subprocess.run([sys.executable, "-c", code], env=env, cwd=backend, capture_output=True, text=True)


@pytest.mark.parametrize("value", ["", "x", "9", "-1"])
def test_production_refuses_to_start_with_an_invalid_num_proxies(value):
    r = _production_proxies(value)
    # out of range: our message; an empty or non-number value already stops in base.py's int cast
    assert r.returncode != 0
    assert "NUM_PROXIES is set to an invalid value" in r.stderr or "invalid literal for int()" in r.stderr


def test_production_starts_without_num_proxies_and_uses_one():
    r = _production_proxies(None)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "1"


@pytest.mark.parametrize("value", ["0", "1", "2"])
def test_production_uses_the_stated_num_proxies(value):
    r = _production_proxies(value)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == value

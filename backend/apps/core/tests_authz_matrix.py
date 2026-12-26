"""
Spec 00 task 5.2 / spec 01: authorization matrix that runs in CI on every pull request.

1. Every API route that is not public refuses an anonymous caller (never 200 or 5xx).
2. Two users with the same role cannot read or change each other's objects (IDOR).
"""
import re
import uuid

import pytest
from django.contrib.auth import get_user_model
from django.urls import URLPattern, URLResolver, get_resolver
from rest_framework.permissions import AllowAny
from rest_framework.test import APIClient

User = get_user_model()
FAKE = {"uuid": str(uuid.uuid4()), "int": "1", "str": "x", "slug": "x", "path": "x"}
CONVERTER = re.compile(r"<(?:(\w+):)?(\w+)>")

# Public on purpose (visitors, login, webhooks with their own signature, schema).
PUBLIC_PREFIXES = (
    "api/schema/", "api/docs/", "api/redoc/", "api/v1/auth/", "api/v1/legal/", "api/v1/payments/webhooks/",
    "api/v1/payments/packages/", "api/v1/core/plans/", "api/v1/search/", "api/v1/vectors/", "api/v1/skills/",
    "api/v1/public/stats/",  # counts of public jobs only
    "api/v1/jobs/", "api/v1/resume/templates/", "api/v1/employer/companies/search/", "api/v1/rashid/config/",
    "api/v1/monitoring/",
)


def _walk(patterns, prefix=""):
    for p in patterns:
        if isinstance(p, URLResolver):
            yield from _walk(p.url_patterns, prefix + str(p.pattern))
        elif isinstance(p, URLPattern):
            yield prefix + str(p.pattern), p


def _fill(route: str) -> str:
    route = re.sub(r"\(\?P<[^>]+>[^)]*\)", "x", route.replace("^", "").replace("$", ""))
    route = route.replace("\\.", ".").replace("/?", "")
    return "/" + CONVERTER.sub(lambda m: FAKE.get(m.group(1) or "str", "x"), route)


def _protected_routes():
    out = []
    for route, p in _walk(get_resolver().url_patterns):
        if not route.startswith("api/v1/") or route.startswith(PUBLIC_PREFIXES):
            continue
        cls = getattr(p.callback, "cls", None)
        if cls is None:
            continue
        perms = getattr(cls, "permission_classes", None) or []
        if AllowAny in perms:
            continue
        out.append(_fill(route))
    return sorted(set(out))


@pytest.mark.django_db
def test_every_protected_route_refuses_anonymous_callers():
    routes = _protected_routes()
    assert len(routes) > 200  # guards against the walker silently finding nothing
    c = APIClient()
    bad = []
    for url in routes:
        for method in ("get", "post"):
            r = getattr(c, method)(url, {}, format="json")
            if r.status_code not in (401, 403, 404, 405):
                bad.append((method.upper(), url, r.status_code))
    assert not bad, f"anonymous callers got an answer on protected routes: {bad[:10]}"


def _pair(role="jobseeker"):
    a = User.objects.create_user(email="idor-a@example.test", password=None, role=role)
    b = User.objects.create_user(email="idor-b@example.test", password=None, role=role)
    ca, cb = APIClient(), APIClient()
    ca.force_authenticate(a)
    cb.force_authenticate(b)
    return a, b, ca, cb


@pytest.mark.django_db
def test_rashid_conversation_is_private_to_its_owner():
    from apps.rashid.models import RashidConversation

    a, b, ca, cb = _pair()
    conv = RashidConversation.objects.create(user=a)
    url = f"/api/v1/rashid/conversations/{conv.pk}/"
    assert ca.get(url).status_code == 200
    assert cb.get(url).status_code == 404
    assert cb.delete(url).status_code == 404
    assert RashidConversation.objects.filter(pk=conv.pk).exists()
    listing = cb.get("/api/v1/rashid/conversations/").json()
    assert listing["data"]["results"] == []


@pytest.mark.django_db
def test_interview_session_is_private_to_its_owner():
    from apps.interviews.models import InterviewSession

    a, b, ca, cb = _pair()
    s = InterviewSession.objects.create(user=a, interview_type="behavioral", target_role="Engineer")
    url = f"/api/v1/interviews/sessions/{s.pk}/"
    assert ca.get(url).status_code == 200
    assert cb.get(url).status_code == 404
    assert cb.delete(url).status_code == 404
    assert InterviewSession.objects.filter(pk=s.pk).exists()


@pytest.mark.django_db
def test_cover_letter_is_private_to_its_owner():
    from apps.career.models import CoverLetter

    a, b, ca, cb = _pair()
    from tests.factories import JobFactory

    cl = CoverLetter.objects.create(user=a, job=JobFactory(), content="private text", tone="professional",
                                    confidence=0.5, word_count=2, version=1)
    url = f"/api/v1/career/cover-letter/{cl.uuid}/detail/"
    assert cb.get(url).status_code in (403, 404)
    assert cb.patch(url, {"content": "hacked"}, format="json").status_code in (403, 404)
    assert cb.delete(url).status_code in (403, 404)
    cl.refresh_from_db()
    assert cl.pk


@pytest.mark.django_db
def test_candidate_cannot_use_employer_or_admin_apis():
    a, _b, ca, _cb = _pair()
    for url in ("/api/v1/employer/jobs/", "/api/v1/employer/team/", "/api/v1/admin-api/users/",
                "/api/v1/payments/admin/overview/"):
        assert ca.get(url).status_code == 403, url

"""
Spec 00 task 5 (API behaviour): GET contract over every API route.

The route list comes from the URL resolver (the same source drf-spectacular reads), so a new
endpoint is covered the day it is added. Each GET endpoint is called as anonymous, job seeker,
employer, moderator and admin (the staff roles carry an MFA session, with MFA required) and must:

  1. never answer 5xx;
  2. give anonymous callers 200 only when the view is public on purpose;
  3. not give a job seeker 200 on an employer-only view, nor an employer 200 on a job-seeker-only view,
     and no non-public answer to a job seeker or an employer contains the other side's name or e-mail
     (the seeker's id is used for every user_id path parameter, so a missing owner check shows up here);
  4. answer JSON in the project envelope (success and data keys) when it answers JSON.

A 503 is allowed only where EXTERNAL_503 names the route and the outside service. Any other 5xx is a finding.
"""
import re
import uuid

import pytest
from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import URLPattern, URLResolver, get_resolver
from rest_framework.permissions import AllowAny, IsAuthenticatedOrReadOnly
from rest_framework.test import APIClient, APIRequestFactory

User = get_user_model()
CONVERTER = re.compile(r"<(?:(\w+):)?(\w+)>")
ROLES = ("anonymous", "jobseeker", "employer", "moderator", "admin")
ENVELOPE = {"success", "data"}
# Distinctive names: a candidate-only or employer-only answer that carries the other side's data contains one.
MARK_SEEKER = "Zqseekermark"
MARK_EMPLOYER = "Zqemployermark"
OTHER_SIDE = {
    "jobseeker": ("contract-employer@example.test", MARK_EMPLOYER),
    "employer": ("contract-seeker@example.test", MARK_SEEKER),
}

# Routes that are not JSON on purpose (file downloads, HTML docs, redirects, health text).
NON_JSON_PREFIXES = ("api/schema/", "api/docs/", "api/redoc/")

# Public although permission_classes does not say so and get_permissions cannot be evaluated: prefix -> reason.
PUBLIC_BY_DESIGN = {
    "api/v1/payments/webhooks/": "payment provider callbacks, verified by signature",
}

# 503 is the documented answer when an outside service is down. Test run has no Redis or Celery worker, so
# the dependency check fails on purpose. route -> reason. Any other 5xx on these routes still fails.
EXTERNAL_503 = {
    "api/v1/monitoring/health/": "dependency check (Redis, Celery) reports 503 when a dependency is down",
    # Payments are switched off in tests (PAYMENTS_ENABLED false): the card gateway return check answers the same
    # documented 503 payments_disabled as checkout, so no browser treats a return as a paid order.
    "api/v1/payments/mpgs/return/": "payments switched off: 503 payments_disabled, the same answer as checkout",
}


def _walk(patterns, prefix=""):
    for p in patterns:
        if isinstance(p, URLResolver):
            yield from _walk(p.url_patterns, prefix + str(p.pattern))
        elif isinstance(p, URLPattern):
            yield prefix + str(p.pattern), p


def _has_get(callback) -> bool:
    actions = getattr(callback, "actions", None)
    if actions is not None:
        return "get" in actions
    cls = getattr(callback, "cls", None)
    return cls is not None and hasattr(cls, "get") and "get" in [m.lower() for m in cls.http_method_names]


def _routes():
    out = {}
    for route, p in _walk(get_resolver().url_patterns):
        if not route.startswith("api/") or "(?P<format>" in route or "<format>" in route or "drf_format_suffix" in route:
            continue
        if not _has_get(p.callback):
            continue
        out[route] = p
    return out


ROUTES = _routes()


def _perm_classes(pattern):
    """Permission classes that apply to GET: the view's get_permissions() for a GET when it can be built."""
    cls = getattr(pattern.callback, "cls", None)
    try:
        view = cls(**getattr(pattern.callback, "initkwargs", {}))
        request = APIRequestFactory().get("/")
        view.request = view.initialize_request(request)
        view.action = (getattr(pattern.callback, "actions", None) or {}).get("get")
        view.format_kwarg = None
        return [type(p) for p in view.get_permissions()]
    except Exception:
        return list(getattr(cls, "permission_classes", None) or [])


def _is_public(route, pattern) -> bool:
    if route.startswith(NON_JSON_PREFIXES) or route.startswith(tuple(PUBLIC_BY_DESIGN)):
        return True
    return any(p in (AllowAny, IsAuthenticatedOrReadOnly) for p in _perm_classes(pattern))


def _names(pattern):
    return {p.__name__ for p in _perm_classes(pattern)}


def _seeker_only(pattern):
    return "IsJobSeeker" in _names(pattern)


def _employer_only(pattern):
    return bool(_names(pattern) & {"IsEmployer", "IsVerifiedEmployer"})


@pytest.fixture
def world(db):
    from apps.accounts.models_mfa import StaffMFA
    from apps.core.models import AdminRoleAssignment
    from tests.factories import CompanyFactory, JobFactory

    def mk(email, role, first="T"):
        return User.objects.create_user(email=email, password=None, role=role, first_name=first, last_name="U")

    seeker = mk("contract-seeker@example.test", "jobseeker", MARK_SEEKER)
    employer = mk("contract-employer@example.test", "employer", MARK_EMPLOYER)
    moderator = mk("contract-mod@example.test", "jobseeker")
    AdminRoleAssignment.objects.create(user=moderator, role="job_moderator")
    admin = mk("contract-admin@example.test", "admin")
    for staff in (moderator, admin):
        StaffMFA.objects.create(user=staff, secret="JBSWY3DPEHPK3PXP", confirmed_at="2026-01-01T00:00:00Z")
    job = JobFactory()
    company = CompanyFactory()
    clients = {"anonymous": APIClient()}
    from apps.accounts.views import get_tokens_for_user

    for name, user, mfa in (("jobseeker", seeker, False), ("employer", employer, False),
                            ("moderator", moderator, True), ("admin", admin, True)):
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {get_tokens_for_user(user, mfa=mfa)['access']}")
        clients[name] = c
    return {"clients": clients, "seeker": seeker, "job": job, "company": company}


def _values(world):
    job, company, seeker = world["job"], world["company"], world["seeker"]
    return {
        "pk": str(job.pk), "id": str(job.pk), "job_id": str(job.pk), "slug": job.slug, "job_slug": job.slug,
        "uuid": str(job.uuid), "job_uuid": str(job.uuid), "user_id": str(seeker.pk),
        "company_id": str(company.pk), "company_uuid": str(company.uuid),
    }


def _fill(route, values):
    route = re.sub(r"\(\?P<(\w+)>[^)]*\)", lambda m: values.get(m.group(1), "1"), route)
    route = route.replace("^", "").replace("$", "").replace("\\.", ".").replace("/?", "")
    fake = {"uuid": str(uuid.uuid4()), "int": "1", "str": "x", "slug": "x", "path": "x"}

    def sub(m):
        conv, name = m.group(1) or "str", m.group(2)
        return values.get(name) if name in values and conv in ("str", "slug", "int", "uuid") and _fits(conv, values[name]) else fake[conv]

    return "/" + CONVERTER.sub(sub, route)


def _fits(conv, value):
    if conv == "int":
        return value.isdigit()
    if conv == "uuid":
        try:
            uuid.UUID(value)
            return True
        except ValueError:
            return False
    return True


def test_route_list_and_role_detection_find_something():
    assert len(ROUTES) > 250, len(ROUTES)
    # If these go to zero the role checks below would pass for the wrong reason. No GET view uses IsJobSeeker today,
    # so the candidate side is covered by the cross-role data check, not by a permission class.
    assert sum(_employer_only(p) for p in ROUTES.values()) >= 5
    assert sum(_is_public(r, p) for r, p in ROUTES.items()) >= 20


@pytest.mark.django_db
@override_settings(ADMIN_MFA_REQUIRED=True, DEBUG=False)
def test_get_contract_for_every_role(world):
    values = _values(world)
    problems = {"5xx": [], "anon_leak": [], "seeker_on_employer": [], "employer_on_seeker": [], "not_envelope": [], "cross_role_data": []}
    called = 0
    for route, pattern in sorted(ROUTES.items()):
        url = _fill(route, values)
        public = _is_public(route, pattern)
        for role in ROLES:
            resp = world["clients"][role].get(url)
            called += 1
            tag = f"{role} GET {url} -> {resp.status_code}"
            if resp.status_code >= 500:
                if not (resp.status_code == 503 and route in EXTERNAL_503):
                    problems["5xx"].append(tag)
                continue
            if role == "anonymous" and resp.status_code == 200 and not public:
                problems["anon_leak"].append(tag)
            if role in OTHER_SIDE and not public and resp.status_code < 400:
                body = resp.content.decode("utf-8", "replace")
                if any(m in body for m in OTHER_SIDE[role]):
                    problems["cross_role_data"].append(tag)
            if role == "jobseeker" and resp.status_code == 200 and _employer_only(pattern):
                problems["seeker_on_employer"].append(tag)
            if role == "employer" and resp.status_code == 200 and _seeker_only(pattern):
                problems["employer_on_seeker"].append(tag)
            ctype = resp.headers.get("Content-Type", "")
            if "json" in ctype and not route.startswith(NON_JSON_PREFIXES):
                body = resp.json() if resp.content else None
                if not (isinstance(body, dict) and ENVELOPE <= set(body)):
                    problems["not_envelope"].append(tag)
    assert called >= 250 * len(ROLES)
    assert not any(problems.values()), {k: v[:15] for k, v in problems.items() if v}

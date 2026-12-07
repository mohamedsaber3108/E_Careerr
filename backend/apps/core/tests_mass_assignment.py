"""
AUDIT 6.3: mass assignment, table driven.

The list of write serializers comes from the URL resolver: for every /api/v1/ route whose view a normal user can
reach and that can write, collect the serializers it writes through (serializer_class, get_serializer_class for the
create/update actions, and `XSerializer(data=...)` calls in the view's module). For each one, every writable field
that is sensitive (by field name or by the model attribute it maps to) must be in ALLOWED with a reason. A new
writable `role`, `company`, `status` and so on therefore fails this test until it is made read-only or justified.
"""
import importlib
import inspect
import re
from types import SimpleNamespace

import pytest
from django.contrib.auth.models import AnonymousUser
from django.urls import URLPattern, URLResolver, get_resolver
from rest_framework import serializers
from rest_framework.permissions import AllowAny

SENSITIVE = {
    "role", "is_staff", "is_superuser", "is_admin", "is_verified", "verified_at", "verified_by", "email_verified",
    "balance", "credits", "ai_credits", "plan", "subscription", "company", "company_id", "owner", "owner_id",
    "user", "user_id", "employer", "employer_id", "status", "quality_state", "apply_url_verified",
    "price", "price_cents", "amount", "total", "is_active", "is_deleted", "permissions", "groups", "password",
}

# (module, class, field) -> why a normal user may set it.
ALLOWED = {
    # credentials typed by the user
    ("apps.accounts.serializers", "RegisterSerializer", "password"): "sign-up input; write-only, hashed by create_user",
    ("apps.accounts.serializers", "LoginSerializer", "password"): "login input; write-only, never stored",
    # the user's own planning objects, not moderated by anyone
    ("apps.career.serializers", "CareerGoalActionCreateSerializer", "status"): "user's own goal action",
    ("apps.career.serializers", "CareerGoalActionSerializer", "status"): "user's own goal action",
    ("apps.career.serializers", "CareerGoalSerializer", "status"): "user's own career goal",
    ("apps.users.serializers", "AlertSerializer", "is_active"): "user's own job alert on/off",
    ("apps.rashid.serializers", "RashidConversationSerializer", "is_active"): "user's own conversation archive flag",
    ("apps.notifications.serializers", "NotificationBulkUpdateSerializer", "status"): "user marks own notifications read",
    ("apps.notifications.serializers", "NotificationUpdateSerializer", "status"): "user marks own notification read",
    ("apps.notifications.serializers", "UserNotificationSerializer", "status"): "own notification; view filters by user",
    # "role" and "status" that are not account privileges
    ("apps.career.serializers_onboarding", "OnboardingGoalsSerializer", "role"): "target job title, not an account role",
    ("apps.rashid.serializers", "RashidConfigSerializer", "is_active"):
        "PATCH is checked inside the view: role admin plus an MFA session (tests_mfa_hardening_more)",
    # employer work on its own data (object scoped to the employer by the viewset queryset)
    ("apps.employers.serializers", "CandidateRankingUpdateSerializer", "status"): "employer reviews its own ranking",
    ("apps.employers.serializers", "JobApplicationSerializer", "status"): "employer moves its own applicants; CanViewApplicants",
    ("apps.employers.serializers", "TalentPoolSerializer", "is_active"): "employer's own pool on/off",
    ("apps.employers.serializers", "EmployerTeamInviteSerializer", "role"): "owner/admin invites; owner role is not offered",
    ("apps.employers.serializers", "AddCandidateSerializer", "user_id"): "picks a candidate; only discoverable users accepted",
    ("apps.employers.serializers", "TalentDiscoveryCreateSerializer", "user"): "picks a candidate; only discoverable users accepted",
    # onboarding choices that start unverified and need admin review
    ("apps.employers.serializers", "EmployerRegistrationSerializer", "company_id"): "creates an unverified profile; admin verifies",
    ("apps.employers.serializers", "EmployerProfileWriteSerializer", "company"): "create-time choice; update drops it (tests_idor_matrix)",
    ("apps.employers.company_claim_views", "CompanyClaimCreateSerializer", "company_id"): "a claim is reviewed by an admin",
}

# Views a normal user cannot reach are skipped by their permission class names.
STAFF_WORDS = ("Admin", "Staff", "HasAdminPermission", "IsSuperUser", "Superuser")


def _walk(patterns, prefix=""):
    for p in patterns:
        if isinstance(p, URLResolver):
            yield from _walk(p.url_patterns, prefix + str(p.pattern))
        elif isinstance(p, URLPattern):
            yield prefix + str(p.pattern), p


def _perm_names(cls):
    names = []
    for perm in getattr(cls, "permission_classes", None) or []:
        names.append(getattr(perm, "__name__", type(perm).__name__))
    return names


def _write_methods(cls):
    return [m for m in ("post", "put", "patch") if hasattr(cls, m)] or (["post"] if hasattr(cls, "actions") else [])


def _staff_only(cls):
    """True when every write method of the view is behind a staff permission (checked per method)."""
    base = list(_perm_names(cls))
    if any(w in n for n in base for w in STAFF_WORDS):
        return True
    methods = _write_methods(cls) or ["post"]
    for method in methods:
        names = []
        try:
            view = cls()
            view.action = {"post": "create", "put": "update", "patch": "partial_update"}[method]
            view.request = SimpleNamespace(user=AnonymousUser(), method=method.upper(), query_params={}, data={})
            view.kwargs, view.args = {}, ()
            names = [type(p).__name__ for p in view.get_permissions()]
        except Exception:
            return False
        if not any(w in n for n in names for w in STAFF_WORDS):
            return False
    return True


def _can_write(cls):
    methods = {m.lower() for m in getattr(cls, "http_method_names", [])}
    if hasattr(cls, "actions"):
        return True
    return bool({"post", "put", "patch"} & methods) and any(
        hasattr(cls, m) for m in ("post", "put", "patch", "create", "update", "partial_update"))


def _view_source(cls) -> str:
    """Source of a class-based view, or of the function behind an @api_view."""
    try:
        return inspect.getsource(cls)
    except (OSError, TypeError):
        pass  # @api_view builds the class at run time; read the function behind its handlers
    parts = []
    for name in ("get", "post", "put", "patch", "delete"):
        handler = getattr(cls, name, None)
        for cell in getattr(handler, "__closure__", None) or ():
            func = cell.cell_contents
            if inspect.isfunction(func):
                try:
                    parts.append(inspect.getsource(func))
                except OSError:
                    pass
    return "\n".join(parts)


def _serializers_of(cls):
    found = set()
    base = getattr(cls, "serializer_class", None)
    if inspect.isclass(base) and issubclass(base, serializers.BaseSerializer):
        found.add(base)
    for action in ("create", "update", "partial_update", None):
        try:
            view = cls()
            view.action = action
            view.request = SimpleNamespace(user=AnonymousUser(), method="POST", query_params={}, data={})
            view.kwargs, view.args, view.format_kwarg = {}, (), None
            got = view.get_serializer_class()
        except Exception:
            continue
        if inspect.isclass(got) and issubclass(got, serializers.BaseSerializer):
            found.add(got)
    try:
        module = importlib.import_module(cls.__module__)
        source = _view_source(cls)  # this view's own code, not the whole module
        for name in set(re.findall(r"\b(\w+Serializer)\(\s*(?:[^()]*,\s*)?data=", source)):
            obj = getattr(module, name, None)
            if inspect.isclass(obj) and issubclass(obj, serializers.BaseSerializer):
                found.add(obj)
    except Exception:
        pass
    return found


def _writable_sensitive(serializer_cls):
    try:
        fields = serializer_cls().fields
    except Exception:
        return None
    out = []
    for name, field in fields.items():
        if field.read_only:
            continue
        source = (getattr(field, "source", "") or name).split(".")[0]
        if name in SENSITIVE or source in SENSITIVE:
            out.append(name)
    return out


def collect():
    """{(module, class): sorted([(field, [route, ...])])} for every user-reachable write serializer."""
    table = {}
    for route, pattern in _walk(get_resolver().url_patterns):
        if not route.startswith("api/v1/"):
            continue
        cls = getattr(pattern.callback, "cls", None)
        if cls is None or _staff_only(cls) or not _can_write(cls):
            continue
        for ser in _serializers_of(cls):
            if not ser.__module__.startswith("apps."):
                continue
            hits = _writable_sensitive(ser)
            for field in hits or []:
                table.setdefault((ser.__module__, ser.__name__, field), set()).add(route)
    return table


@pytest.mark.django_db
def test_no_user_facing_write_serializer_accepts_a_sensitive_field():
    table = collect()
    assert len(_serializers_seen()) > 40, "resolver walk found too few write serializers"
    unexpected = {k: sorted(v)[:2] for k, v in table.items() if k not in ALLOWED}
    assert not unexpected, "writable sensitive fields (make read-only or set from request.user):\n" + "\n".join(
        f"  {m}.{c}.{f}  <- {r}" for (m, c, f), r in sorted(unexpected.items()))


def _serializers_seen():
    seen = set()
    for route, pattern in _walk(get_resolver().url_patterns):
        cls = getattr(pattern.callback, "cls", None)
        if route.startswith("api/v1/") and cls is not None and not _staff_only(cls) and _can_write(cls):
            seen |= _serializers_of(cls)
    return seen


def test_every_allowed_entry_is_still_needed():
    stale = [k for k in ALLOWED if k not in collect_cached()]
    assert not stale, f"ALLOWED entries that no longer match a writable field: {stale}"


_CACHE = {}


def collect_cached():
    if "t" not in _CACHE:
        _CACHE["t"] = collect()
    return _CACHE["t"]


# ── behaviour of the fields this audit locked ────────────────────────────────

@pytest.mark.django_db
def test_interview_results_cannot_be_written_by_the_candidate():
    from django.contrib.auth import get_user_model
    from rest_framework.test import APIClient

    from apps.interviews.models import InterviewSession

    user = get_user_model().objects.create_user(email="p11-ma-int@example.test", password=None, role="jobseeker")
    s = InterviewSession.objects.create(user=user, interview_type="behavioral", target_role="Engineer")
    c = APIClient()
    c.force_authenticate(user)
    c.patch(f"/api/v1/interviews/sessions/{s.pk}/", {"status": "completed", "overall_score": 100,
                                                      "feedback_summary": "perfect", "score_breakdown": {"x": 1}},
            format="json")
    s.refresh_from_db()
    assert s.status == "in_progress" and not s.overall_score and not s.feedback_summary


@pytest.mark.django_db
def test_an_employer_cannot_repoint_a_ranking_or_a_discovery():
    from django.contrib.auth import get_user_model
    from rest_framework.test import APIClient

    from apps.employers.models import (
        CandidateRanking, EmployerProfile, EmployerTeamMember, TalentDiscovery,
    )
    from apps.jobs.models import Company
    from tests.factories import JobFactory

    User = get_user_model()
    company = Company.objects.create(name="MA Co", slug="ma-co", industry="technology", is_active=True)
    owner = User.objects.create_user(email="p11-ma-emp@example.test", password=None, role="employer")
    profile = EmployerProfile.objects.create(user=owner, company=company, job_title="HR", is_verified=True)
    EmployerTeamMember.objects.create(user=owner, company=company, role="owner", accepted_at="2026-01-01T00:00:00Z")
    other_company = Company.objects.create(name="MA Other", slug="ma-other", industry="finance", is_active=True)
    other_user = User.objects.create_user(email="p11-ma-emp2@example.test", password=None, role="employer")
    other_profile = EmployerProfile.objects.create(user=other_user, company=other_company, job_title="HR",
                                                   is_verified=True)
    cand, cand2 = (User.objects.create_user(email=f"p11-ma-c{i}@example.test", password=None, role="jobseeker")
                   for i in range(2))
    job = JobFactory(company=company)
    ranking = CandidateRanking.objects.create(employer=profile, user=cand, job=job, overall_score=50,
                                              skill_match_score=50, experience_score=50, education_score=50,
                                              salary_expectation_score=50)
    from apps.career.models import CareerProfile

    CareerProfile.objects.update_or_create(user=cand, defaults={"is_discoverable": True})
    discovery = TalentDiscovery.objects.create(employer=profile, user=cand, source="search")
    c = APIClient()
    c.force_authenticate(owner)
    c.patch(f"/api/v1/employer/rankings/{ranking.pk}/",
            {"employer": other_profile.pk, "user": cand2.pk, "status": "shortlisted"}, format="json")
    ranking.refresh_from_db()
    assert ranking.employer_id == profile.pk and ranking.user_id == cand.pk
    c.patch(f"/api/v1/employer/talent-discoveries/{discovery.pk}/",
            {"employer": other_profile.pk, "user": cand2.pk, "notes": "n"}, format="json")
    discovery.refresh_from_db()
    assert discovery.employer_id == profile.pk and discovery.user_id == cand.pk


@pytest.mark.django_db
def test_a_new_assessment_is_a_draft_whatever_the_client_sends():
    from django.contrib.auth import get_user_model
    from rest_framework.test import APIClient

    from apps.assessment.models import Assessment

    user = get_user_model().objects.create_user(email="p11-ma-as@example.test", password=None, role="jobseeker")
    c = APIClient()
    c.force_authenticate(user)
    c.post("/api/v1/assessment/assessments/", {"assessment_type": "technical", "title": "Mine", "description": "d",
                                               "difficulty": "easy", "time_limit_minutes": 10, "max_attempts": 1,
                                               "passing_score": 50, "total_points": 100, "status": "active"},
           format="json")
    made = Assessment.objects.filter(title="Mine").first()
    assert made is None or made.status == "draft"


def test_moderation_and_identity_fields_are_read_only_in_the_serializers():
    from apps.employers.company_claim_views import CompanyClaimSerializer
    from apps.employers.serializers import (
        CandidateRankingSerializer, EmployerProfileSerializer, JobPostingDetailSerializer, TalentDiscoverySerializer,
    )

    assert not CompanyClaimSerializer().fields["company"].write_only and CompanyClaimSerializer().fields["company"].read_only
    assert "company_id" not in EmployerProfileSerializer().fields
    assert JobPostingDetailSerializer().fields["apply_url_verified"].read_only
    for name in ("employer", "user", "job", "status"):
        assert CandidateRankingSerializer().fields[name].read_only
    for name in ("employer", "user"):
        assert TalentDiscoverySerializer().fields[name].read_only

"""
P11: object-level authorization (IDOR / BOLA) and mass-assignment tests.

Two candidates (A, B) and two companies (A, B). Every object endpoint must refuse the other
user's id with 403 or 404 and leave the object untouched. Update endpoints must ignore fields
the caller may not set (role, is_staff, balance, company, owner).
"""
import uuid

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.employers.models import (
    EmployerProfile, EmployerTeamMember, JobApplication, JobPosting, TalentPool,
)
from apps.jobs.models import Company
from tests.factories import JobFactory

User = get_user_model()
REFUSED = (403, 404)

pytestmark = pytest.mark.django_db


def _client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def cands():
    a = User.objects.create_user(email="p11-cand-a@example.test", password=None, role="jobseeker")
    b = User.objects.create_user(email="p11-cand-b@example.test", password=None, role="jobseeker")
    return a, b, _client(a), _client(b)


@pytest.fixture
def companies():
    def _make(tag):
        company = Company.objects.create(name=f"P11 {tag}", slug=f"p11-{tag}", industry="technology",
                                         is_active=True, website=f"https://{tag}.example.com")
        user = User.objects.create_user(email=f"p11-emp-{tag}@example.test", password=None, role="employer")
        profile = EmployerProfile.objects.create(user=user, company=company, job_title="HR", is_verified=True)
        EmployerTeamMember.objects.create(user=user, company=company, role="owner", accepted_at="2026-01-01T00:00:00Z")
        return company, user, profile, _client(user)

    return _make("a"), _make("b")


def _posting(profile, company, title="Posting"):
    return JobPosting.objects.create(
        employer=profile, company=company, title=title, description="d", requirements="r",
        apply_url=f"{company.website}/apply", status="draft", location="Cairo",
    )


# ── candidate objects ─────────────────────────────────────────────────────────

def test_application_is_private_to_its_candidate(cands):
    a, b, ca, cb = cands
    app = JobApplication.objects.create(user=a, job=JobFactory())
    url = f"/api/v1/users/me/applications/{app.pk}/"
    assert ca.get(url).status_code == 200
    assert cb.get(url).status_code in REFUSED
    assert cb.get("/api/v1/users/me/applications/").json().get("count", 0) == 0


def test_saved_job_is_private_to_its_candidate(cands):
    from apps.users.models import SavedJob

    a, b, ca, cb = cands
    saved = SavedJob.objects.create(user=a, job=JobFactory())
    assert cb.delete(f"/api/v1/users/me/saved-jobs/{saved.pk}/").status_code in REFUSED
    assert SavedJob.objects.filter(pk=saved.pk).exists()


def test_resume_is_private_to_its_candidate(cands):
    from apps.resume.models import Resume

    a, b, ca, cb = cands
    r = Resume.objects.create(user=a, title="Private CV")
    base = f"/api/v1/resume/resumes/{r.uuid}/"
    assert ca.get(base).status_code == 200
    assert cb.get(base).status_code in REFUSED
    assert cb.put(f"{base}update/", {"title": "hijacked"}, format="json").status_code in REFUSED
    assert cb.delete(f"{base}delete/").status_code in REFUSED
    r.refresh_from_db()
    assert r.title == "Private CV"
    assert [x["uuid"] if "uuid" in x else x.get("id") for x in
            (cb.get("/api/v1/resume/resumes/").json().get("data") or [])] == []


def test_cover_letter_is_private_to_its_candidate(cands):
    from apps.career.models import CoverLetter

    a, b, ca, cb = cands
    cl = CoverLetter.objects.create(user=a, job=JobFactory(), content="private", tone="professional",
                                    confidence=0.5, word_count=1, version=1)
    url = f"/api/v1/career/cover-letter/{cl.uuid}/detail/"
    assert cb.get(url).status_code in REFUSED
    assert cb.patch(url, {"content": "hacked"}, format="json").status_code in REFUSED
    assert cb.delete(url).status_code in REFUSED
    cl.refresh_from_db()
    assert cl.content == "private"


def test_user_notification_is_private_to_its_owner(cands):
    from apps.notifications.models import UserNotification

    a, b, ca, cb = cands
    n = UserNotification.objects.create(user=a, notification_type="system", title="t", message="m")
    assert cb.patch(f"/api/v1/users/me/notifications/{n.uuid}/", {}, format="json").status_code in REFUSED
    n.refresh_from_db()
    assert n.status != "read"
    # the notifications app route is keyed by the same id; the other user never gets a 200
    for method in ("get", "put", "delete"):
        r = getattr(cb, method)(f"/api/v1/notifications/notifications/{n.uuid}/", {}, format="json")
        assert r.status_code != 200, method
    assert UserNotification.objects.filter(pk=n.pk).exists()


def test_rashid_conversation_and_memory_are_private(cands):
    from apps.rashid.models import RashidConversation, RashidMemory, RashidStoryBank

    a, b, ca, cb = cands
    conv = RashidConversation.objects.create(user=a)
    mem = RashidMemory.objects.create(user=a, kind="goal", text="secret goal")
    story = RashidStoryBank.objects.create(user=a, situation="s", task="t", action="a", result="r")

    conv_url = f"/api/v1/rashid/conversations/{conv.pk}/"
    assert cb.get(conv_url).status_code in REFUSED
    assert cb.patch(conv_url, {"title": "x"}, format="json").status_code in REFUSED
    assert cb.delete(conv_url).status_code in REFUSED

    assert cb.get("/api/v1/rashid/memory/").json()["data"]["items"] == []
    assert cb.delete(f"/api/v1/rashid/memory/{mem.pk}/").status_code in REFUSED
    story_url = f"/api/v1/rashid/stories/{story.pk}/"
    assert cb.get(story_url).status_code in REFUSED
    assert cb.delete(story_url).status_code in REFUSED

    assert RashidConversation.objects.filter(pk=conv.pk).exists()
    assert RashidMemory.objects.filter(pk=mem.pk).exists()
    assert RashidStoryBank.objects.filter(pk=story.pk).exists()
    # B wiping "all memory" must only touch B's own notes
    assert cb.delete("/api/v1/rashid/memory/").status_code == 200
    assert RashidMemory.objects.filter(pk=mem.pk).exists()


# ── employer objects ──────────────────────────────────────────────────────────

def test_job_posting_is_private_to_its_company(companies):
    (co_a, _ua, pa, ca), (co_b, _ub, pb, cb) = companies
    posting = _posting(pa, co_a, "A posting")
    url = f"/api/v1/employer/jobs/{posting.pk}/"
    assert ca.get(url).status_code == 200
    for method, body in (("get", None), ("patch", {"title": "x"}), ("delete", None)):
        r = getattr(cb, method)(url, body, format="json") if body else getattr(cb, method)(url)
        assert r.status_code in REFUSED, method
    for action in ("publish", "close", "applicants"):
        verb = "get" if action == "applicants" else "post"
        assert getattr(cb, verb)(f"{url}{action}/").status_code in REFUSED, action
    assert cb.get(f"/api/v1/employer/postings/{posting.pk}/ats-analysis/").status_code in REFUSED
    posting.refresh_from_db()
    assert posting.title == "A posting" and posting.status == "draft"
    assert not _ids_in(cb.get("/api/v1/employer/jobs/"), "A posting")


def _ids_in(response, needle):
    return needle in response.content.decode()


def test_employer_applications_are_private_to_the_posting_company(companies, cands):
    (co_a, _ua, pa, ca), (co_b, _ub, pb, cb) = companies
    candidate, _b, _cc, _cd = cands
    posting = _posting(pa, co_a)
    job = JobFactory(company=co_a)
    posting.mirrored_job = job
    posting.save()
    app = JobApplication.objects.create(user=candidate, job=job)
    url = f"/api/v1/employer/applications/{app.pk}/"
    assert ca.get(url).status_code == 200
    assert cb.get(url).status_code in REFUSED
    assert cb.patch(url, {"status": "rejected"}, format="json").status_code in REFUSED
    assert cb.get(f"{url}cv/").status_code in REFUSED
    for action in ("shortlist", "reject"):
        assert cb.post(f"{url}{action}/").status_code in REFUSED, action
    app.refresh_from_db()
    assert app.status == "applied"
    assert not _ids_in(cb.get("/api/v1/employer/applications/"), candidate.email)


def test_talent_pool_is_private_to_its_company(companies, cands):
    (co_a, _ua, pa, ca), (co_b, _ub, pb, cb) = companies
    other, _x, _y, _z = cands
    pool = TalentPool.objects.create(employer=pa, name="A pool")
    url = f"/api/v1/employer/talent-pools/{pool.pk}/"
    assert ca.get(url).status_code == 200
    assert cb.get(url).status_code in REFUSED
    assert cb.patch(url, {"name": "x"}, format="json").status_code in REFUSED
    assert cb.delete(url).status_code in REFUSED
    assert cb.post(f"{url}add_candidate/", {"user_id": other.pk}, format="json").status_code in REFUSED
    assert cb.delete(f"{url}remove-candidate/{other.pk}/").status_code in REFUSED
    assert cb.patch(f"{url}update-candidate/{other.pk}/", {"notes": "x"}, format="json").status_code in REFUSED
    assert cb.post(f"{url}rank/", {}, format="json").status_code in REFUSED
    pool.refresh_from_db()
    assert pool.name == "A pool"
    assert not _ids_in(cb.get("/api/v1/employer/talent-pools/"), "A pool")


def test_team_is_private_to_its_company(companies):
    (co_a, ua, pa, ca), (co_b, ub, pb, cb) = companies
    member_user = User.objects.create_user(email="p11-member@example.test", password=None, role="employer")
    member = EmployerTeamMember.objects.create(user=member_user, company=co_a, role="viewer",
                                               accepted_at="2026-01-01T00:00:00Z")
    url = f"/api/v1/employer/team/{member.pk}/"
    assert cb.patch(url, {"role": "owner"}, format="json").status_code in REFUSED
    assert cb.delete(url).status_code in REFUSED
    member.refresh_from_db()
    assert member.role == "viewer" and member.is_active
    assert not _ids_in(cb.get("/api/v1/employer/team/"), "p11-member@example.test")


def test_candidate_cannot_reach_any_employer_object(cands, companies):
    (co_a, _ua, pa, _ca), _b = companies
    _a, _b2, c1, _c2 = cands
    posting = _posting(pa, co_a)
    pool = TalentPool.objects.create(employer=pa, name="pool")
    for url in (f"/api/v1/employer/jobs/{posting.pk}/", f"/api/v1/employer/talent-pools/{pool.pk}/",
                "/api/v1/employer/team/", "/api/v1/employer/applications/"):
        assert c1.get(url).status_code in REFUSED, url


def test_unknown_ids_are_404_not_500(cands):
    _a, _b, ca, _cb = cands
    for url in (f"/api/v1/users/me/applications/999999/", f"/api/v1/resume/resumes/{uuid.uuid4()}/",
                f"/api/v1/rashid/conversations/999999/", "/api/v1/rashid/memory/999999/"):
        assert ca.get(url).status_code in (404, 405), url


# ── mass assignment ───────────────────────────────────────────────────────────

def test_profile_update_ignores_role_staff_status_and_balance_fields(cands):
    a, _b, ca, _cb = cands
    r = ca.patch("/api/v1/users/me/", {
        "first_name": "Renamed", "role": "admin", "is_staff": True, "is_superuser": True,
        "status": "suspended", "is_active": False, "email": "taken-over@example.test", "uuid": str(uuid.uuid4()),
        "balance": 99999, "ai_credits": 99999, "credits": 99999, "plan": "enterprise",
    }, format="json")
    assert r.status_code == 200
    before_uuid = a.uuid
    a.refresh_from_db()
    assert a.first_name == "Renamed"
    assert (a.role, a.is_staff, a.is_superuser, a.is_active) == ("jobseeker", False, False, True)
    assert a.status == "active" and a.email == "p11-cand-a@example.test" and a.uuid == before_uuid
    for attr in ("balance", "ai_credits", "credits"):
        assert not hasattr(a, attr) or getattr(a, attr) != 99999


def test_registration_ignores_privileged_fields(client, live_policies):
    r = APIClient().post("/api/v1/auth/register/", {
        "email": "p11-register@example.test", "password": "E2ETestPass!2345", "first_name": "A",
        "last_name": "B", "role": "admin", "is_staff": True, "is_superuser": True, "status": "active",
        "accept_terms": True, "terms_accepted": True,
    }, format="json")
    user = User.objects.filter(email="p11-register@example.test").first()
    if r.status_code in (200, 201):
        assert user is not None
        assert user.role != "admin" and not user.is_staff and not user.is_superuser
    else:
        # refused for a missing consent field is fine; creating a privileged user is not
        assert user is None or (user.role != "admin" and not user.is_staff and not user.is_superuser)


def test_job_posting_update_ignores_company_employer_and_status(companies):
    (co_a, _ua, pa, ca), (co_b, _ub, pb, _cb) = companies
    posting = _posting(pa, co_a)
    r = ca.patch(f"/api/v1/employer/jobs/{posting.pk}/", {
        "title": "New title", "company": co_b.pk, "company_id": co_b.pk, "employer": pb.pk,
        "employer_id": pb.pk, "status": "published", "mirrored_job": None,
    }, format="json")
    assert r.status_code == 200
    posting.refresh_from_db()
    assert posting.title == "New title"
    assert posting.company_id == co_a.pk and posting.employer_id == pa.pk
    assert posting.status == "draft"


def test_employer_profile_update_ignores_company_id(companies):
    (co_a, _ua, pa, ca), (co_b, _ub, pb, _cb) = companies
    r = ca.patch(f"/api/v1/employer/profile/{pa.pk}/", {"job_title": "CTO", "company": co_b.pk, "company_id": co_b.pk,
                                                      "is_verified": False}, format="json")
    assert r.status_code in (200, 400)
    pa.refresh_from_db()
    assert pa.company_id == co_a.pk


def test_employer_profile_update_cannot_self_verify(companies):
    (co_a, _ua, pa, ca), _b = companies
    pa.is_verified = False
    pa.save()
    ca.patch(f"/api/v1/employer/profile/{pa.pk}/", {"is_verified": True, "verified_at": "2026-01-01T00:00:00Z"},
             format="json")
    pa.refresh_from_db()
    assert pa.is_verified is False and pa.verified_at is None


def test_talent_pool_update_ignores_owner(companies):
    (co_a, _ua, pa, ca), (co_b, _ub, pb, _cb) = companies
    pool = TalentPool.objects.create(employer=pa, name="A pool")
    r = ca.patch(f"/api/v1/employer/talent-pools/{pool.pk}/", {"name": "Renamed", "employer": pb.pk,
                                                               "employer_id": pb.pk}, format="json")
    assert r.status_code == 200
    pool.refresh_from_db()
    assert pool.name == "Renamed" and pool.employer_id == pa.pk


def test_team_update_ignores_company_and_user(companies):
    (co_a, ua, pa, ca), (co_b, ub, pb, _cb) = companies
    member_user = User.objects.create_user(email="p11-member2@example.test", password=None, role="employer")
    member = EmployerTeamMember.objects.create(user=member_user, company=co_a, role="viewer",
                                               accepted_at="2026-01-01T00:00:00Z")
    ca.patch(f"/api/v1/employer/team/{member.pk}/", {"role": "recruiter", "company": co_b.pk, "user": ub.pk},
             format="json")
    member.refresh_from_db()
    assert member.company_id == co_a.pk and member.user_id == member_user.pk and member.role == "recruiter"


def test_cover_letter_and_conversation_updates_ignore_owner(cands):
    from apps.career.models import CoverLetter
    from apps.rashid.models import RashidConversation

    a, b, ca, _cb = cands
    cl = CoverLetter.objects.create(user=a, job=JobFactory(), content="mine", tone="professional",
                                    confidence=0.5, word_count=1, version=1)
    ca.patch(f"/api/v1/career/cover-letter/{cl.uuid}/detail/", {"content": "edited", "user": b.pk, "user_id": b.pk},
             format="json")
    cl.refresh_from_db()
    assert cl.user_id == a.pk

    conv = RashidConversation.objects.create(user=a)
    ca.patch(f"/api/v1/rashid/conversations/{conv.pk}/", {"title": "t", "user": b.pk, "user_id": b.pk}, format="json")
    conv.refresh_from_db()
    assert conv.user_id == a.pk


def test_employer_profile_update_ignores_company_when_other_fields_change(companies):
    (co_a, _ua, pa, ca), (co_b, _ub, pb, _cb) = companies
    r = ca.put(f"/api/v1/employer/profile/{pa.pk}/", {"company": co_b.pk, "job_title": "CEO", "phone": "123"},
               format="json")
    assert r.status_code in (200, 400)
    pa.refresh_from_db()
    assert pa.company_id == co_a.pk
    if r.status_code == 200:
        assert pa.job_title == "CEO"


# ── public and admin-adjacent endpoints ───────────────────────────────────────

def test_cms_public_read_serves_published_content_only(cands):
    from apps.core.models import FeatureFlag

    FeatureFlag.objects.update_or_create(key="cms_console", defaults={"label": "x", "is_enabled": True})
    admin = User.objects.create_user(email="p11-cms-admin@example.test", password=None, role="admin")
    created = _client(admin).post("/api/v1/admin-api/cms/blocks/", {
        "page": "p11page", "key": "hero", "content_en": {"title": "DRAFT SECRET"}, "content_ar": {"title": "مسودة"},
    }, format="json")
    assert created.status_code == 201, created.content
    _a, _b, ca, _cb = cands
    for client in (APIClient(), ca):
        r = client.get("/api/v1/core/cms/blocks/?page=p11page")
        assert r.status_code == 200
        assert r.json()["data"]["blocks"] == {}
        assert "DRAFT SECRET" not in r.content.decode()
    # a candidate cannot use the admin CMS API
    assert ca.get("/api/v1/admin-api/cms/blocks/").status_code in REFUSED
    assert ca.post("/api/v1/admin-api/cms/blocks/", {"page": "p11page", "key": "k"}, format="json").status_code in REFUSED


def test_onboarding_wizard_state_is_private_to_the_user(cands):
    from apps.career.models import OnboardingProgress
    from apps.core.models import FeatureFlag
    from apps.career import onboarding_service

    FeatureFlag.objects.update_or_create(key=onboarding_service.WIZARD_FLAG,
                                         defaults={"label": "wizard", "is_enabled": True})
    a, b, ca, cb = cands
    OnboardingProgress.objects.update_or_create(user=a, defaults={"steps_completed": ["goals", "portfolio"]})
    assert ca.get("/api/v1/career/onboarding/wizard/").json()["data"]["steps_completed"] == ["goals", "portfolio"]
    assert cb.get("/api/v1/career/onboarding/wizard/").json()["data"]["steps_completed"] == []
    # a user id in the body of a write is ignored: B's write never lands on A
    from apps.career.models import CareerProfile

    cb.put("/api/v1/career/onboarding/goals/", {"role": "Hacker", "user": a.pk, "user_id": a.pk}, format="json")
    assert "Hacker" not in str(CareerProfile.objects.filter(user=a).values_list("target_roles", flat=True))


def test_analytics_events_cannot_be_attributed_to_another_user(cands):
    from apps.events.models import EventLog as Event

    a, b, ca, cb = cands
    before = Event.objects.count()
    r = cb.post("/api/v1/analytics/events/", {"events": [
        {"name": "not_a_real_event", "properties": {"user": a.pk, "user_id": a.pk}}]}, format="json")
    assert r.status_code == 400
    assert Event.objects.count() == before
    assert APIClient().post("/api/v1/analytics/events/", {"events": "nope"}, format="json").status_code == 400
    assert not Event.objects.filter(user=a).exists()


def test_rashid_memory_delete_all_is_scoped_and_anonymous_is_refused(cands):
    from apps.rashid.models import RashidMemory

    a, b, ca, cb = cands
    RashidMemory.objects.create(user=a, kind="goal", text="a-goal")
    RashidMemory.objects.create(user=b, kind="goal", text="b-goal")
    assert APIClient().get("/api/v1/rashid/memory/").status_code in (401, 403)
    assert [m["text"] for m in ca.get("/api/v1/rashid/memory/").json()["data"]["items"]] == ["a-goal"]
    assert cb.delete("/api/v1/rashid/memory/").json()["data"]["deleted"] == 1
    assert RashidMemory.objects.filter(user=a).count() == 1

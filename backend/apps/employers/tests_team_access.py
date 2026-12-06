"""
AUDIT.md 12.2: employer team access. A removed or not-yet-accepted member has no access to the company's data,
and a role change applies on the very next request.
"""
import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.employers.models import EmployerProfile, EmployerTeamMember, JobPosting, TalentPool
from apps.jobs.models import Company

User = get_user_model()
pytestmark = pytest.mark.django_db
REFUSED = (403, 404)

LISTS = ["/api/v1/employer/jobs/", "/api/v1/employer/applications/", "/api/v1/employer/talent-pools/",
         "/api/v1/employer/talent-discoveries/", "/api/v1/employer/rankings/", "/api/v1/employer/team/"]


def _client(user):
    c = APIClient(raise_request_exception=False)
    c.force_authenticate(user)
    return c


@pytest.fixture
def company():
    return Company.objects.create(name="Team Co", slug="team-co", industry="technology", is_active=True,
                                  website="https://team-co.example.com")


@pytest.fixture
def owner(company):
    user = User.objects.create_user(email="team-owner@example.test", password=None, role="employer")
    profile = EmployerProfile.objects.create(user=user, company=company, job_title="HR", is_verified=True)
    EmployerTeamMember.objects.create(user=user, company=company, role="owner", accepted_at=timezone.now())
    JobPosting.objects.create(employer=profile, company=company, title="SECRET-TEAM-JOB", description="d",
                              requirements="r", apply_url="https://team-co.example.com/a", status="draft",
                              location="Cairo")
    TalentPool.objects.create(employer=profile, name="SECRET-TEAM-POOL")
    return user


def _member(company, email, role="recruiter", accepted=True, active=True):
    user = User.objects.create_user(email=email, password=None, role="employer")
    row = EmployerTeamMember.objects.create(user=user, company=company, role=role, is_active=active,
                                            accepted_at=timezone.now() if accepted else None)
    return user, row


def _body(r):
    return r.content.decode()


def test_an_accepted_member_can_read_company_data_without_a_server_error(company, owner):
    member, _ = _member(company, "team-ok@example.test")
    for url in LISTS:
        r = _client(member).get(url)
        assert r.status_code < 500, (url, r.status_code)


@pytest.mark.parametrize("kind", ["removed", "pending"])
def test_removed_or_pending_member_sees_nothing_of_the_company(company, owner, kind):
    member, _ = _member(company, f"team-{kind}@example.test", accepted=(kind != "pending"), active=(kind != "removed"))
    c = _client(member)
    for url in LISTS:
        r = c.get(url)
        assert r.status_code in REFUSED, (url, r.status_code)
        assert "SECRET-TEAM" not in _body(r)
    job = JobPosting.objects.get(title="SECRET-TEAM-JOB")
    pool = TalentPool.objects.get(name="SECRET-TEAM-POOL")
    for url in (f"/api/v1/employer/jobs/{job.pk}/", f"/api/v1/employer/talent-pools/{pool.pk}/",
                f"/api/v1/employer/jobs/{job.pk}/applicants/"):
        assert c.get(url).status_code in REFUSED, url
    assert c.post("/api/v1/employer/jobs/", {"title": "x"}, format="json").status_code in REFUSED
    assert c.post("/api/v1/employer/team/invite/", {"email": "x@example.test", "role": "viewer"},
                  format="json").status_code in REFUSED


def test_removing_a_member_through_the_api_cuts_access_on_the_next_request(company, owner):
    member, row = _member(company, "team-fired@example.test")
    assert _client(member).get("/api/v1/employer/jobs/").status_code < 500
    assert _client(owner).delete(f"/api/v1/employer/team/{row.pk}/").status_code == 204
    r = _client(member).get("/api/v1/employer/jobs/")
    assert r.status_code in REFUSED and "SECRET-TEAM" not in _body(r)


def test_a_role_change_applies_on_the_next_request(company, owner):
    member, row = _member(company, "team-demoted@example.test", role="recruiter")
    c = _client(member)
    payload = {"title": "Backend", "description": "d", "requirements": "r", "location": "Cairo",
               "apply_url": "https://team-co.example.com/apply", "employment_type": "full_time",
               "experience_level": "mid", "remote_type": "onsite"}
    first = c.post("/api/v1/employer/jobs/", payload, format="json")
    assert first.status_code not in REFUSED and first.status_code < 500, first.content[:200]
    assert _client(owner).patch(f"/api/v1/employer/team/{row.pk}/", {"role": "viewer"}, format="json").status_code == 200
    assert c.post("/api/v1/employer/jobs/", payload, format="json").status_code == 403
    # a viewer still reads, and cannot manage the team
    assert c.get("/api/v1/employer/jobs/").status_code < 500
    assert c.patch(f"/api/v1/employer/team/{row.pk}/", {"role": "owner"}, format="json").status_code == 403


def test_a_member_of_another_company_sees_nothing_of_this_one(company, owner):
    other = Company.objects.create(name="Other Co", slug="other-co", industry="finance", is_active=True)
    EmployerProfile.objects.create(user=(u := User.objects.create_user(email="o@example.test", password=None,
                                                                       role="employer")), company=other,
                                   job_title="HR", is_verified=True)
    for url in LISTS:
        assert "SECRET-TEAM" not in _body(_client(u).get(url)), url


# ── company comes from the membership, never from the request (12.2) ─────────

def test_company_id_in_query_or_body_never_widens_what_an_employer_sees(company, owner):
    other = Company.objects.create(name="Other Co 2", slug="other-co-2", industry="finance", is_active=True,
                                   website="https://other2.example.com")
    other_user = User.objects.create_user(email="other2@example.test", password=None, role="employer")
    other_profile = EmployerProfile.objects.create(user=other_user, company=other, job_title="HR", is_verified=True)
    JobPosting.objects.create(employer=other_profile, company=other, title="OTHER-CO-JOB", description="d",
                              requirements="r", apply_url="https://other2.example.com/a", status="draft",
                              location="Cairo")
    c = _client(owner)
    for qs in (f"?company_id={other.pk}", f"?company={other.pk}", f"?employer={other_profile.pk}"):
        for url in ("/api/v1/employer/jobs/", "/api/v1/employer/applications/", "/api/v1/employer/talent-pools/",
                    "/api/v1/employer/team/"):
            body = _body(c.get(url + qs))
            assert "OTHER-CO" not in body and "other2@example.test" not in body, (url, qs)
    r = c.post("/api/v1/employer/jobs/", {"title": "Mine", "description": "d", "requirements": "r",
                                          "location": "Cairo", "apply_url": "https://team-co.example.com/x",
                                          "employment_type": "full_time", "experience_level": "mid",
                                          "remote_type": "onsite", "company": other.pk, "company_id": other.pk},
               format="json")
    assert r.status_code == 201, r.content[:300]
    assert JobPosting.objects.get(title="Mine").company_id == company.pk


def test_team_invites_attach_to_the_callers_company_only(company, owner):
    other = Company.objects.create(name="Other Co 3", slug="other-co-3", industry="finance", is_active=True)
    r = _client(owner).post("/api/v1/employer/team/invite/", {"email": "newbie@example.test", "role": "viewer",
                                                              "company": other.pk, "company_id": other.pk},
                            format="json")
    assert r.status_code in (200, 201), r.content[:300]
    row = EmployerTeamMember.objects.get(invite_email="newbie@example.test")
    assert row.company_id == company.pk


# ── file downloads are authorized at the endpoint (12.2) ────────────────────

def test_applicant_cv_is_only_reachable_through_the_authorized_endpoint(company, owner):
    from django.core.files.base import ContentFile

    from apps.employers.models import JobApplication
    from tests.factories import JobFactory

    posting = JobPosting.objects.get(title="SECRET-TEAM-JOB")
    job = JobFactory(company=company)
    posting.mirrored_job = job
    posting.save()
    applicant = User.objects.create_user(email="cv-applicant@example.test", password=None, role="jobseeker")
    app = JobApplication.objects.create(user=applicant, job=job)
    app.cv_snapshot.save("cv.pdf", ContentFile(b"%PDF-1.4 secret cv"))
    detail = _client(owner).get(f"/api/v1/employer/applications/{app.pk}/")
    assert detail.status_code == 200
    body = _body(detail)
    assert "/media/" not in body and "application_cvs" not in body, "bare media URL leaked to the employer"
    assert f"/api/v1/employer/applications/{app.pk}/cv/" in body
    assert _client(applicant).get(f"/api/v1/employer/applications/{app.pk}/cv/").status_code in REFUSED

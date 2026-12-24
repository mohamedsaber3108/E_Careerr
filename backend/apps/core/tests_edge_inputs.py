"""
AUDIT 12.12: edge inputs on the main write APIs. One table per API: each row is a field and the kind of value it
holds; every hostile value for that kind is sent and the answer must never be a 5xx. Over-long text must be a 400
(never a database error), negative or absurd numbers must be a 400, and unicode, emoji and right-to-left text must
come back intact.
"""
import uuid

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

User = get_user_model()
pytestmark = pytest.mark.django_db

UNICODE = "مرحبا بالعالم 😀 שלום עולם \u202eRTL\u202c Ünïcödé 日本語"
LONG = "x" * 20_000

# value sets by kind. "bad" values must be refused with 400; "odd" values only need to never be a 5xx.
TEXT_ODD = [None, "", "   ", ["a"], {"a": 1}, 123, True, 1.5, UNICODE, "\x00null", "<script>alert(1)</script>"]
NUM_BAD = [-1, -10**9, 10**12, 10**30, "abc", "1e999", [1], {"a": 1}]
NUM_ODD = [None, "", 0, 1.5, True, "NaN", "Infinity", 2**63, -2**63]


def _client(user=None):
    c = APIClient(raise_request_exception=False)
    if user is not None:
        c.force_authenticate(user)
    return c


def _send(client, method, url, payload):
    return getattr(client, method)(url, payload, format="json")


def _assert_no_500(resp, ctx):
    assert resp.status_code < 500, f"{ctx}: HTTP {resp.status_code} {resp.content[:200]!r}"


def run_table(client, method, url, base, table, *, max_len=None, setup=None):
    """table: {field: kind}; kind is 'text', 'short' (a max length applies), 'num' or 'url'."""
    for field, kind in table.items():
        values = []
        if kind in ("text", "short", "url"):
            values += TEXT_ODD
        if kind == "short":
            values += [LONG, "x" * ((max_len or {}).get(field, 255) + 1)]
        if kind == "url":
            values += ["not a url", "javascript:alert(1)", "http://" + "a" * 5000 + ".com", UNICODE]
        if kind == "num":
            values += NUM_ODD + NUM_BAD
        for value in values:
            if setup:
                setup()
            resp = _send(client, method, url, {**base, field: value})
            _assert_no_500(resp, f"{method.upper()} {url} {field}={str(value)[:40]!r}")
            if kind == "short" and isinstance(value, str) and len(value) > (max_len or {}).get(field, 255) \
                    and "\x00" not in value:
                assert resp.status_code == 400, f"{url} {field}: over-long text was accepted ({resp.status_code})"
            if kind == "num" and value in NUM_BAD and not isinstance(value, (list, dict)):
                assert resp.status_code == 400, f"{url} {field}={value!r}: nonsense number accepted ({resp.status_code})"


# ── register ──────────────────────────────────────────────────────────────────

REGISTER_BASE = {"email": "p11-edge@example.test", "password": "EdgePass123!xy", "password_confirm": "EdgePass123!xy",
                 "first_name": "E", "last_name": "D"}


def test_register_edge_inputs(live_policies):
    table = {"first_name": "short", "last_name": "short", "email": "short", "password": "text"}
    for field, kind in table.items():
        for value in TEXT_ODD + [LONG, "x" * 400 + "@example.test", UNICODE, "a@b", "@@", " ", "ü@exämple.test"]:
            payload = {**REGISTER_BASE, field: value, "email": f"p11-{uuid.uuid4().hex[:8]}@example.test"} \
                if field != "email" else {**REGISTER_BASE, "email": value}
            if field == "password":
                payload["password_confirm"] = value
            resp = _send(_client(), "post", "/api/v1/auth/register/", payload)
            _assert_no_500(resp, f"register {field}={str(value)[:30]!r}")
    over = _send(_client(), "post", "/api/v1/auth/register/", {**REGISTER_BASE, "first_name": "x" * 151,
                                                               "email": "p11-long-first@example.test"})
    assert over.status_code == 400


def test_register_keeps_unicode_names_intact(live_policies):
    r = _send(_client(), "post", "/api/v1/auth/register/", {**REGISTER_BASE, "email": "p11-uni@example.test",
                                                           "first_name": "محمد 😀", "last_name": "Ünal 日本"})
    assert r.status_code == 201, r.content[:200]
    user = User.objects.get(email="p11-uni@example.test")
    assert (user.first_name, user.last_name) == ("محمد 😀", "Ünal 日本")
    me = _client(user).get("/api/v1/users/me/").json()["data"]
    assert me["first_name"] == "محمد 😀"


# ── profile (account and career profile) ─────────────────────────────────────

@pytest.fixture
def person():
    return User.objects.create_user(email="p11-edge-person@example.test", password=None, role="jobseeker",
                                    first_name="A", last_name="B")


def test_account_profile_edge_inputs(person):
    run_table(_client(person), "patch", "/api/v1/users/me/", {}, {"first_name": "short", "last_name": "short"},
              max_len={"first_name": 150, "last_name": 150})
    r = _send(_client(person), "patch", "/api/v1/users/me/", {"first_name": UNICODE[:100], "last_name": "😀"})
    assert r.status_code == 200
    person.refresh_from_db()
    assert person.first_name == UNICODE[:100] and person.last_name == "😀"


CAREER_TABLE = {
    "experience_years": "num", "target_salary_min": "num", "min_match_score": "num",
    "current_role": "short", "current_company": "short", "github_username": "short", "portfolio_url": "url",
}
CAREER_MAX = {"current_role": 200, "current_company": 200, "github_username": 100, "portfolio_url": 200}


def test_career_profile_edge_inputs(person):
    run_table(_client(person), "patch", "/api/v1/career/profile/", {}, CAREER_TABLE, max_len=CAREER_MAX)


def test_career_profile_refuses_invalid_input_instead_of_pretending_it_worked(person):
    r = _send(_client(person), "patch", "/api/v1/career/profile/", {"experience_years": -5})
    assert r.status_code == 400
    r = _send(_client(person), "patch", "/api/v1/career/profile/", {"current_role": "x" * 5000})
    assert r.status_code == 400


def test_career_profile_keeps_unicode_intact(person):
    r = _send(_client(person), "patch", "/api/v1/career/profile/", {"current_role": "مهندس 😀 Ünal",
                                                                    "experience_years": 3})
    assert r.status_code == 200
    assert _client(person).get("/api/v1/career/profile/").json()["data"]["current_role"] == "مهندس 😀 Ünal"


# ── CV text fields (resume builder) ──────────────────────────────────────────

RESUME_TABLE = {"title": "short", "summary": "text"}


def test_resume_create_edge_inputs(person):
    run_table(_client(person), "post", "/api/v1/resume/resumes/", {"title": "T"}, RESUME_TABLE, max_len={"title": 200})


def test_resume_update_edge_inputs(person):
    from apps.resume.models import Resume

    resume = Resume.objects.create(user=person, title="Mine")
    url = f"/api/v1/resume/resumes/{resume.uuid}/update/"
    run_table(_client(person), "put", url, {}, RESUME_TABLE, max_len={"title": 200})
    for field in ("experience", "education", "skills", "personal_info", "languages"):
        for value in (None, "", "text", 5, [], {}, [None], [[]], {"a": {"b": [1, 2, {"c": None}]}}, [UNICODE]):
            r = _send(_client(person), "put", url, {field: value})
            _assert_no_500(r, f"resume update {field}={str(value)[:30]!r}")


def test_resume_keeps_unicode_and_rtl_intact(person):
    r = _send(_client(person), "post", "/api/v1/resume/resumes/", {"title": "سيرتي 😀", "summary": UNICODE})
    assert r.status_code in (200, 201), r.content[:200]
    body = r.json()["data"]
    assert body["title"] == "سيرتي 😀" and body["summary"] == UNICODE


# ── job posting ──────────────────────────────────────────────────────────────

@pytest.fixture
def employer():
    from apps.employers.models import EmployerProfile, EmployerTeamMember
    from apps.jobs.models import Company

    company = Company.objects.create(name="Edge Co", slug="edge-co", industry="technology", is_active=True,
                                     website="https://edge-co.example.com")
    user = User.objects.create_user(email="p11-edge-emp@example.test", password=None, role="employer")
    EmployerProfile.objects.create(user=user, company=company, job_title="HR", is_verified=True)
    EmployerTeamMember.objects.create(user=user, company=company, role="owner", accepted_at=timezone.now())
    return user


JOB_BASE = {"title": "Engineer", "description": "d", "requirements": "r", "location": "Cairo",
            "apply_url": "https://edge-co.example.com/apply", "employment_type": "full_time",
            "experience_level": "mid", "remote_type": "onsite"}
JOB_TABLE = {"title": "short", "location": "short", "description": "text", "requirements": "text",
             "salary_min": "num", "salary_max": "num", "apply_url": "url"}
JOB_MAX = {"title": 200, "location": 200}


def test_job_posting_edge_inputs(employer):
    run_table(_client(employer), "post", "/api/v1/employer/jobs/", JOB_BASE, JOB_TABLE, max_len=JOB_MAX)


def test_job_posting_rejects_inverted_or_negative_salary(employer):
    c = _client(employer)
    assert _send(c, "post", "/api/v1/employer/jobs/", {**JOB_BASE, "salary_min": 9000, "salary_max": 100}).status_code == 400
    assert _send(c, "post", "/api/v1/employer/jobs/", {**JOB_BASE, "salary_min": -5}).status_code == 400
    assert _send(c, "post", "/api/v1/employer/jobs/", {**JOB_BASE, "salary_currency": "EGPX"}).status_code == 400


def test_job_posting_keeps_unicode_intact(employer):
    r = _send(_client(employer), "post", "/api/v1/employer/jobs/", {**JOB_BASE, "title": "مهندس برمجيات 😀",
                                                                  "description": UNICODE})
    assert r.status_code == 201, r.content[:300]
    from apps.employers.models import JobPosting

    posting = JobPosting.objects.get()
    assert posting.title == "مهندس برمجيات 😀" and posting.description == UNICODE


def test_job_posting_missing_null_and_empty_required_fields_are_400_not_500(employer):
    c = _client(employer)
    for field in ("title", "description", "requirements", "location"):  # apply_url is optional: empty means quick apply (P04)
        for value in ("MISSING", None, ""):
            payload = {k: v for k, v in JOB_BASE.items() if k != field}
            if value != "MISSING":
                payload[field] = value
            r = _send(c, "post", "/api/v1/employer/jobs/", payload)
            assert r.status_code == 400, f"{field}={value!r}: {r.status_code}"


# ── cover letter ─────────────────────────────────────────────────────────────

def test_cover_letter_refuses_a_bad_tone_and_flag_with_400(person, monkeypatch):
    from rest_framework.views import APIView

    from tests.factories import JobFactory

    monkeypatch.setattr(APIView, "check_permissions", lambda self, request: None)  # entitlements are not the subject
    job = JobFactory(status="active")
    url = f"/api/v1/career/cover-letter/{job.uuid}/"
    c = _client(person)
    for body in ({"tone": "x" * 5000}, {"tone": ["a"]}, {"tone": 5}, {"tone": {"a": 1}}, {"regenerate": "maybe"},
                 {"regenerate": [1]}):
        r = _send(c, "post", url, body)
        assert r.status_code == 400, f"{body!r}: {r.status_code} {r.content[:120]!r}"


# ── contact ───────────────────────────────────────────────────────────────────

def test_contact_form_missing_null_empty_and_oversized_input_is_400_not_500(monkeypatch):
    """POST /api/v1/core/contact/ (public). Bad input is a 400 with field errors; it never reaches the mailer."""
    from apps.core.contact import ContactSenderThrottle, ContactThrottle

    monkeypatch.setattr(ContactSenderThrottle, "rate", "1000/hour")
    monkeypatch.setattr(ContactThrottle, "rate", "1000/hour")  # the 5 an hour limit is not the subject
    base = {"name": "Sara Ali", "email": "sara@example.com", "topic": "general", "message": "Hello, a question please."}
    c = APIClient()
    for field in ("name", "email", "message"):
        for value in ("MISSING", None, ""):
            payload = {k: v for k, v in base.items() if k != field}
            if value != "MISSING":
                payload[field] = value
            r = _send(c, "post", "/api/v1/core/contact/", payload)
            assert r.status_code == 400, f"{field}={value!r}: {r.status_code}"
    for payload in ({**base, "message": "x" * 5000}, {**base, "name": "a\nb"}, {**base, "topic": "nope"},
                    {**base, "email": "not-an-email"}):
        assert _send(c, "post", "/api/v1/core/contact/", payload).status_code == 400, payload


# ── search q and paging ──────────────────────────────────────────────────────

SEARCH_URLS = ["/api/v1/search/jobs/", "/api/v1/jobs/", "/api/v1/search/autocomplete/"]


@pytest.mark.slow  # the search backend is not running here, so each call waits for a connection error
@pytest.mark.parametrize("url", SEARCH_URLS)
def test_search_query_and_paging_edge_inputs(url):
    c = _client()
    for q in ("", "x" * 10_000, UNICODE, "%", "'; --", "\x00", "(((", "😀" * 500):
        _assert_no_500(c.get(url, {"q": q}), f"GET {url} q={q[:20]!r}")
    for key in ("page", "page_size", "limit", "salary_min"):
        for value in ("abc", "-1", "0", "NaN", "9" * 40, ""):
            _assert_no_500(c.get(url, {key: value}), f"GET {url} {key}={value!r}")


def test_job_deadline_and_publication_dates_are_set_by_the_server_not_the_poster(employer):
    """The posting has no client-set deadline: published_at and expires_at are ignored in the request."""
    from apps.employers.models import JobPosting

    past = (timezone.now() - timezone.timedelta(days=400)).isoformat() if hasattr(timezone, "timedelta") else \
        "2020-01-01T00:00:00Z"
    r = _send(_client(employer), "post", "/api/v1/employer/jobs/", {**JOB_BASE, "expires_at": "2020-01-01T00:00:00Z",
                                                                  "published_at": past, "deadline": "1999-01-01"})
    assert r.status_code == 201, r.content[:200]
    posting = JobPosting.objects.get()
    assert posting.expires_at is None and posting.published_at is None


# ── company claims still accept their document and evidence type (read-only on output only) ──

def test_a_company_claim_can_still_be_created_with_a_document_and_evidence_type(person, monkeypatch):
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.core import upload_security
    from apps.jobs.models import Company, CompanyClaim

    monkeypatch.setattr(upload_security, "scan_stream_for_malware",
                        lambda f: upload_security.MalwareScanResult(clean=True))
    company = Company.objects.create(name="Claim Co", slug="claim-co", industry="technology", is_active=True)
    pdf = SimpleUploadedFile("proof.pdf", b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF", content_type="application/pdf")
    r = _client(person).post("/api/v1/employer/company-claims/", {"company_id": company.pk,
                                                                 "evidence_type": "document", "document": pdf},
                             format="multipart")
    assert r.status_code == 201, r.content[:300]
    claim = CompanyClaim.objects.get()
    assert claim.evidence_type == "document" and claim.document and claim.company_id == company.pk
    # the response shows them, and a later PATCH or PUT is not offered at all
    assert r.json()["data"]["evidence_type"] == "document"
    assert _client(person).patch(f"/api/v1/employer/company-claims/{claim.pk}/", {"company": 999},
                                 format="json").status_code == 405

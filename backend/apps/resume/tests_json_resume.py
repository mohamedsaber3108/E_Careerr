"""JSON Resume mapper and API tests. [SHC-07]"""
import json
import uuid

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.resume import json_resume as jr
from apps.resume.models import Resume

User = get_user_model()

AR = "مهندس برمجيات في القاهرة"


def _resume(user, **kw):
    data = dict(
        user=user,
        personal_info={"full_name": "أحمد علي", "email": "a@example.com", "phone": "+20 100 000 0000",
                       "location": "القاهرة، مصر", "linkedin": "https://linkedin.com/in/a",
                       "github": "https://github.com/a", "website": "https://a.example"},
        summary=AR,
        experience=[{"id": "1", "company": "شركة النور", "title": "مطور", "start_date": "2020-01",
                     "end_date": "2022-05", "current": False, "description": "بناء أنظمة"}],
        education=[{"id": "1", "school": "جامعة القاهرة", "degree": "بكالوريوس", "field": "علوم الحاسب",
                    "start_date": "2015", "end_date": "2019", "current": False, "gpa": "3.5"}],
        skills=["Python", "الذكاء الاصطناعي"],
        projects=[{"id": "1", "name": "مشروع", "description": "وصف", "url": "https://p.example",
                   "technologies": ["Django"]}],
        certifications=["AWS شهادة"],
        languages=["العربية", "English"],
        interests=["القراءة"],
    )
    data.update(kw)
    return Resume.objects.create(**data)


def test_mapper_uses_json_resume_field_names(user):
    doc = jr.to_json_resume(_resume(user))
    for key in ("basics", "work", "education", "skills", "languages", "projects", "certificates",
                "awards", "volunteer", "publications", "interests", "references"):
        assert key in doc
    assert doc["basics"]["name"] == "أحمد علي"
    assert doc["work"][0]["position"] == "مطور"
    assert doc["meta"]["version"] == "v1.0.0"
    assert jr.validate_json_resume(doc) == []


def test_arabic_round_trip(user):
    resume = _resume(user)
    doc = json.loads(json.dumps(jr.to_json_resume(resume), ensure_ascii=False))
    updates = jr.from_json_resume(doc)
    assert updates["personal_info"] == resume.personal_info
    assert updates["summary"] == AR
    assert updates["skills"] == resume.skills
    assert updates["languages"] == resume.languages
    assert updates["certifications"] == resume.certifications
    assert updates["interests"] == resume.interests
    assert updates["experience"][0]["company"] == "شركة النور"
    assert updates["experience"][0]["current"] is False
    assert updates["education"][0]["field"] == "علوم الحاسب"
    assert updates["projects"][0]["technologies"] == ["Django"]
    assert jr.diff_updates(resume, {k: v for k, v in updates.items() if k in
                                    ("personal_info", "summary", "skills", "languages")}) == {}


def test_from_json_resume_does_not_write(user):
    resume = _resume(user)
    jr.from_json_resume({"basics": {"name": "New"}, "skills": [{"name": "Go"}]})
    resume.refresh_from_db()
    assert resume.skills == ["Python", "الذكاء الاصطناعي"]


@pytest.mark.parametrize("bad", [
    [], "x", {"basics": "no"}, {"work": {}}, {"work": ["a"]}, {"skills": [{"name": 5}]},
    {"work": [{}] * 201}, {"basics": {"summary": "x" * 20001}},
])
def test_validation_rejects_bad_shapes(bad):
    with pytest.raises(jr.JsonResumeError):
        jr.from_json_resume(bad)


def test_unmapped_sections_reported():
    assert jr.unmapped_sections({"awards": [{"title": "x"}], "volunteer": []}) == ["awards"]


@pytest.fixture
def other_client(db):
    other = User.objects.create_user(email="other@gmail.com", password="TestPass123!",
                                     first_name="O", last_name="U", role="user")
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(other).access_token}")
    return c


@pytest.mark.django_db
class TestJsonResumeApi:
    def url(self, rid, tail=""):
        return f"/api/v1/resume/resumes/{rid}/json-resume/{tail}"

    def test_requires_auth(self, api_client, user):
        r = _resume(user)
        assert api_client.get(self.url(r.uuid)).status_code in (401, 403)
        assert api_client.post(self.url(r.uuid, "preview/"), {}, format="json").status_code in (401, 403)

    def test_export_download_keeps_arabic(self, auth_client, user):
        r = _resume(user)
        resp = auth_client.get(self.url(r.uuid))
        assert resp.status_code == 200
        assert "attachment" in resp["Content-Disposition"]
        text = resp.content.decode("utf-8")
        assert "أحمد علي" in text
        assert json.loads(text)["basics"]["name"] == "أحمد علي"

    def test_export_idor(self, other_client, user):
        r = _resume(user)
        assert other_client.get(self.url(r.uuid)).status_code == 404

    def test_preview_idor(self, other_client, user):
        r = _resume(user)
        resp = other_client.post(self.url(r.uuid, "preview/"), {"basics": {"name": "x"}}, format="json")
        assert resp.status_code == 404

    def test_unknown_id_404(self, auth_client):
        assert auth_client.get(self.url(uuid.uuid4())).status_code == 404

    def test_preview_returns_diff_and_writes_nothing(self, auth_client, user):
        r = _resume(user)
        doc = {"basics": {"name": "فاطمة", "summary": "جديد"}, "skills": [{"name": "Go"}],
               "awards": [{"title": "x"}]}
        resp = auth_client.post(self.url(r.uuid, "preview/"), doc, format="json")
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["diff"]["skills"]["after"] == ["Go"]
        assert data["diff"]["summary"]["after"] == "جديد"
        assert data["diff"]["personal_info"]["after"]["full_name"] == "فاطمة"
        assert data["unmapped_sections"] == ["awards"]
        r.refresh_from_db()
        assert r.summary == AR and r.skills == ["Python", "الذكاء الاصطناعي"]

    def test_preview_rejects_invalid(self, auth_client, user):
        r = _resume(user)
        resp = auth_client.post(self.url(r.uuid, "preview/"), {"work": "no"}, format="json")
        assert resp.status_code == 400
        assert resp.json()["errors"]


# ── Review fixes [SHC-07 review] ─────────────────────────────────────────────

NESTED_BAD = [
    {"basics": {"profiles": [{"url": 5}]}},
    {"basics": {"profiles": ["x"]}},
    {"basics": {"profiles": [{}] * 21}},
    {"basics": {"profiles": {}}},
    {"basics": {"location": {"address": 5}}},
    {"basics": {"location": "x"}},
    {"basics": {"name": ["x"]}},
    {"projects": [{"keywords": 5}]},
    {"projects": [{"keywords": "abc"}]},
    {"projects": [{"keywords": [1]}]},
    {"projects": [{"keywords": ["k"] * 51}]},
    {"projects": [{"keywords": ["k" * 20001]}]},
    {"work": [None]},
    {"skills": [{"name": ["a"]}]},
    {"awards": ["x"]},
    {"references": {"a": 1}},
]


@pytest.mark.parametrize("bad", NESTED_BAD)
def test_nested_values_are_validated_with_codes(bad):
    with pytest.raises(jr.JsonResumeError) as exc:
        jr.from_json_resume(bad)
    for e in exc.value.errors:
        assert set(e) == {"path", "code", "message"}


@pytest.mark.parametrize("url", [
    "javascript:alert(1)", "data:text/html,x", "ftp://x.example", "//x.example", "x.example",
    "http://", "https://a b.example", "https://x.example/" + "a" * 2100,
])
def test_url_scheme_allowlist(url):
    for doc in ({"basics": {"url": url}}, {"basics": {"profiles": [{"url": url}]}},
                {"projects": [{"url": url}]}, {"work": [{"url": url}]},
                {"publications": [{"url": url}]}):
        with pytest.raises(jr.JsonResumeError):
            jr.from_json_resume(doc)


def test_http_and_https_urls_accepted():
    out = jr.from_json_resume({"basics": {"url": "HTTPS://a.example/x",
                                          "profiles": [{"network": "GitHub", "url": "http://g.example"}]}})
    assert out["personal_info"]["github"] == "http://g.example"


def test_nesting_depth_limit():
    deep = {"x": 1}
    for _ in range(10):
        deep = {"a": deep}
    with pytest.raises(jr.JsonResumeError) as exc:
        jr.from_json_resume(deep)
    assert exc.value.errors[0]["code"] == "too_deep"


def test_null_values_do_not_crash():
    out = jr.from_json_resume({"basics": {"name": None, "location": None, "profiles": None},
                               "work": [{"name": None}], "skills": [{"name": None}]})
    assert out["personal_info"]["full_name"] == ""
    assert out["skills"] == []


def test_export_skips_malformed_stored_entries(user):
    r = _resume(user, experience=["x", None, 5, {"company": "ok"}], education=[[], "y"],
                projects=["p", {"name": "n", "technologies": "abc"}], skills=["a", 5, None],
                certifications="notalist", languages="x", interests={"a": 1})
    doc = jr.to_json_resume(r)
    assert [w["name"] for w in doc["work"]] == ["ok"]
    assert doc["education"] == []
    assert doc["projects"] == [{"name": "n", "description": ""}]
    assert doc["skills"] == [{"name": "a"}]
    assert doc["certificates"] == [] and doc["languages"] == [] and doc["interests"] == []


def test_export_survives_non_dict_personal_info(user):
    r = _resume(user, personal_info=["x"])
    assert jr.to_json_resume(r)["basics"]["name"] == ""


@pytest.mark.django_db
class TestJsonResumePreviewHardening:
    def url(self, rid):
        return f"/api/v1/resume/resumes/{rid}/json-resume/preview/"

    @pytest.mark.parametrize("doc", NESTED_BAD)
    def test_bad_input_is_400_never_500(self, auth_client, user, doc):
        r = _resume(user)
        resp = auth_client.post(self.url(r.uuid), doc, format="json")
        assert resp.status_code == 400
        assert resp.json()["errors"][0]["code"]

    def test_invalid_json_is_400(self, auth_client, user):
        r = _resume(user)
        resp = auth_client.post(self.url(r.uuid), data=b"{not json", content_type="application/json")
        assert resp.status_code == 400
        assert resp.json()["errors"][0]["code"] == "invalid_json"

    def test_deeply_nested_body_is_400_not_500(self, auth_client, user):
        r = _resume(user)
        body = ("[" * 5000 + "]" * 5000).encode()
        resp = auth_client.post(self.url(r.uuid), data=body, content_type="application/json")
        assert resp.status_code == 400

    def test_oversize_body_is_413(self, auth_client, user):
        r = _resume(user)
        body = json.dumps({"basics": {"summary": "x" * (jr.MAX_BODY_BYTES + 10)}}).encode()
        resp = auth_client.post(self.url(r.uuid), data=body, content_type="application/json")
        assert resp.status_code == 413
        assert resp.json()["errors"][0]["code"] == "payload_too_large"

    def test_declared_content_length_checked_before_parse(self, auth_client, user):
        r = _resume(user)
        resp = auth_client.post(self.url(r.uuid), data=b"{}", content_type="application/json",
                                CONTENT_LENGTH=str(jr.MAX_BODY_BYTES + 1))
        assert resp.status_code == 413

    def test_error_messages_are_translated(self, auth_client, user):
        r = _resume(user)
        # The API sends a stable code and a path; the text follows the active language (English by default).
        resp = auth_client.post(self.url(r.uuid), {"work": "no"}, format="json")
        err = resp.json()["errors"][0]
        assert resp.status_code == 400 and err["code"] == "not_list" and err["path"] == "work"
        assert err["message"] == "work must be a list."
        from django.utils import translation
        with translation.override("ar"):
            ar = jr.validate_json_resume({"work": "no"})[0]["message"]
        assert "work" in ar and "يجب" in ar

    def test_preview_is_throttled(self, auth_client, user, monkeypatch):
        from django.core.cache import cache
        from apps.resume.views import JsonResumePreviewThrottle
        cache.clear()
        monkeypatch.setattr(JsonResumePreviewThrottle, "THROTTLE_RATES", {"json_resume_preview": "2/minute"})
        r = _resume(user)
        codes = [auth_client.post(self.url(r.uuid), {}, format="json").status_code for _i in range(3)]
        cache.clear()
        assert codes == [200, 200, 429]

    def test_throttle_scope_is_configured(self):
        import inspect
        from config.settings import base as base_settings
        assert '"json_resume_preview": "20/minute"' in inspect.getsource(base_settings)

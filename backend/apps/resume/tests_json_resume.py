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

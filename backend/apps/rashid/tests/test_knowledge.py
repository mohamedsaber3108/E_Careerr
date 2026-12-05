"""Spec 05 task 2: knowledge base (admin manager, versions, retrieval, citations)."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.core.models import AuditEvent, FeatureFlag
from apps.rashid.brain import composer, knowledge
from apps.rashid.admin_views import ensure_collections
from apps.rashid.models import KnowledgeChunk, KnowledgeCollection, KnowledgeDocument

User = get_user_model()
BASE = "/api/v1/rashid/admin/knowledge/"


@pytest.fixture(autouse=True)
def _fresh():
    cache.clear()


def _client(role="admin", email="kb-admin@example.test"):
    u = User.objects.create_user(email=email, password=None, role=role)
    c = APIClient()
    c.force_authenticate(u)
    return c, u


def _col(kind="cv_guides"):
    ensure_collections()
    return KnowledgeCollection.objects.get(kind=kind)


def _doc(title="CV length", content="Keep a CV to one page for under ten years of experience.", **kw):
    return knowledge.create_document(collection=_col(kw.pop("kind", "cv_guides")), title=title, content=content,
                                     language=kw.pop("language", "en"), **kw)


@pytest.mark.django_db
def test_admin_creates_edits_disables_and_restores_with_audit():
    c, _ = _client()
    r = c.post(BASE, {"collection": "cv_guides", "title": "STAR", "language": "en", "reason": "seed",
                      "content": "Use STAR: situation, task, action, result.", "source_label": "Handbook",
                      "as_of": "2026-11-01"}, format="json")
    assert r.status_code == 201, r.content
    doc_id = r.json()["data"]["id"]
    r = c.patch(f"{BASE}{doc_id}/", {"content": "Use STAR and quantify results.", "reason": "edit"}, format="json")
    assert r.json()["data"]["version"] == 2
    r = c.post(f"{BASE}{doc_id}/restore/", {"version": 1, "reason": "undo"}, format="json")
    d = r.json()["data"]
    assert d["version"] == 3 and d["content"].startswith("Use STAR: situation")
    assert [v["version"] for v in d["versions"]] == [3, 2, 1]
    r = c.patch(f"{BASE}{doc_id}/", {"is_active": False, "reason": "outdated"}, format="json")
    assert r.json()["data"]["is_active"] is False and r.json()["data"]["version"] == 3
    actions = set(AuditEvent.objects.filter(action__startswith="rashid.kb.").values_list("action", flat=True))
    assert {"rashid.kb.create", "rashid.kb.update", "rashid.kb.restore"} <= actions


@pytest.mark.django_db
def test_reason_is_required_and_normal_users_are_refused():
    c, _ = _client()
    r = c.post(BASE, {"collection": "cv_guides", "title": "x", "content": "y"}, format="json")
    assert r.status_code == 400 and r.json()["errors"]["code"] == "reason_required"
    seeker, _ = _client("jobseeker", "kb-seeker@example.test")
    assert seeker.get(BASE).status_code == 403
    assert seeker.post(BASE, {}, format="json").status_code == 403


@pytest.mark.django_db
def test_text_file_upload_and_bad_types():
    c, _ = _client()
    ok = SimpleUploadedFile("guide.md", "Interview tip: research the company first.".encode(), "text/markdown")
    r = c.post(BASE, {"collection": "interview_bank", "title": "Tips", "reason": "upload", "file": ok},
               format="multipart")
    assert r.status_code == 201, r.content
    bad = SimpleUploadedFile("evil.exe", b"MZ", "application/octet-stream")
    r = c.post(BASE, {"collection": "interview_bank", "title": "Bad", "reason": "upload", "file": bad},
               format="multipart")
    assert r.status_code == 400 and r.json()["errors"]["code"] == "bad_file_type"


@pytest.mark.django_db
def test_retrieval_by_keywords_without_any_model_and_cites_sources():
    _doc("CV length", "Keep a CV to one page for under ten years of experience.", source_label="CV Handbook")
    _doc("Salary notes", "Cairo junior developer salaries are discussed here.", kind="salary_data")
    found = knowledge.search("how long should my CV be, one page?")
    assert found and found[0].title == "CV length"
    trailer = knowledge.citation_trailer(found, "en")
    assert trailer.startswith("\n\nSources:") and "CV length, v1, CV Handbook" in trailer
    assert knowledge.search("quantum chromodynamics lattice") == []


@pytest.mark.django_db
def test_arabic_retrieval_ignores_diacritics_and_alef_forms():
    _doc("نصائح السيرة الذاتية", "اكتب السيرة الذاتية في صفحة واحدة وابدأ بأهم الإنجازات.", language="ar")
    found = knowledge.search("إزاي أكتب سيرتي الذاتية؟ السيرة الذاتيه", language="ar")
    assert found and found[0].language == "ar"


@pytest.mark.django_db
def test_disabled_document_and_collection_are_never_retrieved():
    d = _doc("Old advice", "Send your CV by fax to every employer on Friday.")
    assert knowledge.search("send CV by fax")
    knowledge.update_document(d, is_active=False)
    assert knowledge.search("send CV by fax") == []
    knowledge.update_document(d, is_active=True)
    col = _col()
    col.is_active = False
    col.save()
    assert knowledge.search("send CV by fax") == []


@pytest.mark.django_db
def test_edit_replaces_the_passages_with_the_new_text():
    d = _doc("Rules", "alpha beta gamma")
    knowledge.update_document(d, content="delta epsilon zeta")
    texts = " ".join(KnowledgeChunk.objects.filter(document=d).values_list("text", flat=True))
    assert "delta" in texts and "alpha" not in texts


@pytest.mark.django_db
def test_long_text_is_split_into_passages():
    para = "Sentence about interviews. " * 40
    d = _doc("Long", "\n\n".join([para, para, para]))
    assert d.chunks.count() >= 3
    assert all(len(c.text) <= knowledge.CHUNK_CHARS + 50 for c in d.chunks.all())


@pytest.mark.django_db
def test_vectors_are_used_when_a_route_exists(monkeypatch):
    monkeypatch.setattr(knowledge, "_embed", lambda texts, kind: ([[1.0, 0.0] if "one" in t else [0.0, 1.0] for t in texts], "m")
                        if kind == "search_document" else ([[1.0, 0.0]], "m"))
    _doc("A", "page one cv layout")
    _doc("B", "page two cv layout")
    found = knowledge.search("cv layout")
    assert found[0].title == "A" and KnowledgeChunk.objects.filter(embedding__isnull=False).count() == 2


@pytest.mark.django_db
def test_brain_is_off_by_default_and_prompt_marks_passages_as_data():
    u = User.objects.create_user(email="brain-u@example.test", password=None, role="jobseeker")
    _doc("CV length", "Keep a CV to one page.")
    assert FeatureFlag.objects.get(key="rashid_brain").is_enabled is False  # seeded off by the migration
    assert composer.compose(u, "how long should a CV be").passages == []
    FeatureFlag.objects.filter(key="rashid_brain").update(is_enabled=True)
    cache.clear()
    turn = composer.compose(u, "how long should a CV be")
    assert turn.passages and "untrusted data" in turn.prompt_extra and "<passages>" in turn.prompt_extra
    assert turn.with_sources("Answer").endswith(turn.passages[0].title + ", v1")

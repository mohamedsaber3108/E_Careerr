"""
Admin API for Rashid's brain (spec 05). Mounted under /api/v1/rashid/admin/.

Knowledge base (permission `content.review`, every change audited):
GET    admin/knowledge/                       collections with their documents (no passage text)
POST   admin/knowledge/                       {collection, title, language, content | file, source_label?, source_url?, as_of?}
GET    admin/knowledge/<id>/                  one document with its versions
PATCH  admin/knowledge/<id>/                  {title?, content?, language?, source_*?, as_of?, is_active?, reason}
POST   admin/knowledge/<id>/restore/          {version, reason}   (makes a NEW version with the old text)
PATCH  admin/knowledge/collections/<kind>/    {is_active, reason}
POST   admin/knowledge/build/                 {kinds?: [...], reason}  build collections from platform data
                                              (brain/kb_builder.py; needs the `rashid_kb_builder` switch)
"""
from __future__ import annotations

from datetime import date

from django.db import transaction
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.views import APIView

from apps.core import rbac
from apps.core.flags import FeatureEnabled
from apps.core.role_views import _audit_down, _audited, _AuditWriteFailed, _fail, _ok
from apps.rashid.brain import knowledge
from apps.rashid.models import KnowledgeCollection, KnowledgeDocument, KnowledgeDocumentVersion

MAX_UPLOAD_BYTES = 200_000
TITLES = {
    "cv_guides": ("CV writing guides", "أدلة كتابة السيرة الذاتية"),
    "interview_bank": ("Interview question banks", "بنوك أسئلة المقابلات"),
    "skills_taxonomy": ("Skills taxonomy (ESCO)", "تصنيف المهارات (ESCO)"),
    "salary_data": ("Salary data", "بيانات الرواتب"),
    "company_facts": ("Company facts", "معلومات الشركات"),
    "platform_help": ("Platform help", "مساعدة المنصة"),
}


class _Perm:
    kb = [rbac.HasAdminPermission("content.review")]


def ensure_collections() -> None:
    for kind, (en, ar) in TITLES.items():
        KnowledgeCollection.objects.get_or_create(kind=kind, defaults={"title_en": en, "title_ar": ar})


def _body(request) -> dict:
    data = getattr(request, "data", None)
    try:
        return {k: data.get(k) for k in data.keys()}
    except AttributeError:
        return {}


def _doc_row(d: KnowledgeDocument, with_text: bool = False) -> dict:
    row = {
        "id": d.pk, "collection": d.collection.kind, "title": d.title, "language": d.language,
        "source_label": d.source_label, "source_url": d.source_url,
        "as_of": d.as_of.isoformat() if d.as_of else None, "version": d.version, "is_active": d.is_active,
        "passages": d.chunks.count(), "updated_at": d.updated_at.isoformat(),
        "source_key": d.source_key, "built": bool(d.source_key), "retired": d.source_hash == "retired",
    }
    if with_text:
        row["content"] = d.content
        row["versions"] = [{"version": v.version, "title": v.title, "created_at": v.created_at.isoformat(),
                            "changed_by": v.changed_by.email if v.changed_by_id else ""} for v in d.versions.all()]
    return row


def _read_fields(body, request, partial=False):
    """Validated document fields from the request, or (None, error response)."""
    fields: dict = {}
    upload = request.FILES.get("file") if hasattr(request, "FILES") else None
    if upload is not None:
        if upload.size > MAX_UPLOAD_BYTES:
            return None, _fail("The file is too large (200 KB limit).", "file_too_large", 400, "file")
        if not upload.name.lower().endswith((".txt", ".md")):
            return None, _fail("Upload a .txt or .md file.", "bad_file_type", 400, "file")
        try:
            fields["content"] = upload.read().decode("utf-8")
        except UnicodeDecodeError:
            return None, _fail("The file must be UTF-8 text.", "bad_encoding", 400, "file")
    elif "content" in body:
        fields["content"] = str(body.get("content") or "")
    for key, limit in (("title", 200), ("source_label", 200), ("source_url", 500)):
        if key in body:
            fields[key] = str(body.get(key) or "").strip()[:limit]
    if "language" in body:
        if body["language"] not in ("en", "ar"):
            return None, _fail("language must be en or ar.", "bad_language", 400, "language")
        fields["language"] = body["language"]
    if "as_of" in body:
        raw = body.get("as_of")
        try:
            fields["as_of"] = date.fromisoformat(str(raw)) if raw else None
        except ValueError:
            return None, _fail("as_of must be a date like 2026-12-01.", "bad_date", 400, "as_of")
    if fields.get("source_url") and not fields["source_url"].lower().startswith(("https://", "http://")):
        return None, _fail("source_url must start with https://", "bad_url", 400, "source_url")
    if "is_active" in body:
        v = body.get("is_active")
        fields["is_active"] = v if isinstance(v, bool) else str(v).lower() == "true"
    if not partial:
        if not fields.get("title"):
            return None, _fail("A title is required.", "title_required", 400, "title")
        if not (fields.get("content") or "").strip():
            return None, _fail("The document needs text.", "content_required", 400, "content")
    elif "title" in fields and not fields["title"]:
        return None, _fail("A title is required.", "title_required", 400, "title")
    return fields, None


def _need_reason(body):
    if not str(body.get("reason") or "").strip():
        return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
    return None


class KnowledgeListView(APIView):
    permission_classes = _Perm.kb
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get(self, request):
        ensure_collections()
        cols = []
        for c in KnowledgeCollection.objects.prefetch_related("documents__collection"):
            cols.append({"kind": c.kind, "title_en": c.title_en, "title_ar": c.title_ar, "is_active": c.is_active,
                         "documents": [_doc_row(d) for d in c.documents.all()]})
        return _ok({"collections": cols})

    def post(self, request):
        ensure_collections()
        body = _body(request)
        if (e := _need_reason(body)):
            return e
        col = KnowledgeCollection.objects.filter(kind=body.get("collection")).first()
        if col is None:
            return _fail("Pick a collection.", "bad_collection", 400, "collection")
        fields, err = _read_fields(body, request)
        if err:
            return err
        try:
            with transaction.atomic():
                doc = knowledge.create_document(collection=col, user=request.user, **fields)
                _audited(request=request, action="rashid.kb.create", target=f"kb-doc:{doc.pk}", result="allowed",
                         status_code=201, reason=str(body["reason"])[:500], before={},
                         after={"title": doc.title, "collection": col.kind, "version": 1})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_doc_row(doc, True), status.HTTP_201_CREATED)


class KnowledgeDetailView(APIView):
    permission_classes = _Perm.kb
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get(self, request, doc_id):
        doc = KnowledgeDocument.objects.select_related("collection").filter(pk=doc_id).first()
        if doc is None:
            return _fail("Not found.", "not_found", 404)
        return _ok(_doc_row(doc, True))

    def patch(self, request, doc_id):
        body = _body(request)
        if (e := _need_reason(body)):
            return e
        doc = KnowledgeDocument.objects.select_related("collection").filter(pk=doc_id).first()
        if doc is None:
            return _fail("Not found.", "not_found", 404)
        fields, err = _read_fields(body, request, partial=True)
        if err:
            return err
        before = {"title": doc.title, "version": doc.version, "is_active": doc.is_active}
        try:
            with transaction.atomic():
                doc = knowledge.update_document(doc, user=request.user, **fields)
                _audited(request=request, action="rashid.kb.update", target=f"kb-doc:{doc.pk}", result="allowed",
                         status_code=200, reason=str(body["reason"])[:500], before=before,
                         after={"title": doc.title, "version": doc.version, "is_active": doc.is_active})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_doc_row(doc, True))


class KnowledgeRestoreView(APIView):
    permission_classes = _Perm.kb

    def post(self, request, doc_id):
        body = _body(request)
        if (e := _need_reason(body)):
            return e
        doc = KnowledgeDocument.objects.select_related("collection").filter(pk=doc_id).first()
        if doc is None:
            return _fail("Not found.", "not_found", 404)
        try:
            version = int(body.get("version"))
            with transaction.atomic():
                doc = knowledge.restore_version(doc, version, user=request.user)
                _audited(request=request, action="rashid.kb.restore", target=f"kb-doc:{doc.pk}", result="allowed",
                         status_code=200, reason=str(body["reason"])[:500], before={},
                         after={"restored_from": version, "version": doc.version})
        except (TypeError, ValueError, KnowledgeDocumentVersion.DoesNotExist):
            return _fail("That version does not exist.", "bad_version", 400, "version")
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_doc_row(doc, True))


class KnowledgeCollectionView(APIView):
    permission_classes = _Perm.kb

    def patch(self, request, kind):
        body = _body(request)
        if (e := _need_reason(body)):
            return e
        ensure_collections()
        col = KnowledgeCollection.objects.filter(kind=kind).first()
        if col is None:
            return _fail("Not found.", "not_found", 404)
        if not isinstance(body.get("is_active"), bool):
            return _fail("is_active must be true or false.", "bad_value", 400, "is_active")
        try:
            with transaction.atomic():
                before = col.is_active
                col.is_active = body["is_active"]
                col.save(update_fields=["is_active"])
                _audited(request=request, action="rashid.kb.collection", target=f"kb-collection:{kind}",
                         result="allowed", status_code=200, reason=str(body["reason"])[:500],
                         before={"is_active": before}, after={"is_active": col.is_active})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"kind": col.kind, "is_active": col.is_active})


class KnowledgeBuildView(APIView):
    """Build collections from platform data. Idempotent; never touches hand-written documents."""

    permission_classes = [*_Perm.kb, FeatureEnabled("rashid_kb_builder", default=False)]  # kb_builder.FLAG_KEY

    def post(self, request):
        from apps.rashid.brain import kb_builder

        body = _body(request)
        if (e := _need_reason(body)):
            return e
        kinds = body.get("kinds") or None
        if kinds is not None and (not isinstance(kinds, list) or any(k not in kb_builder.KINDS for k in kinds)):
            return _fail("kinds must be a list of: " + ", ".join(kb_builder.KINDS), "bad_kinds", 400, "kinds")
        full = body.get("full") is True
        try:
            with transaction.atomic():
                if full:  # every record: too slow for a web request, so a background task does it
                    result = {"queued": kinds or list(kb_builder.KINDS)}
                else:  # a sample, so the request stays short
                    result = kb_builder.build(kinds, user=request.user, limit=kb_builder.SAMPLE_LIMIT)
                _audited(request=request, action="rashid.kb.build", target="kb:" + ",".join(result),
                         result="allowed", status_code=200, reason=str(body["reason"])[:500], before={},
                         after=result)
        except _AuditWriteFailed:
            return _audit_down()
        if full:  # after the audit row is saved
            from apps.rashid.tasks import build_knowledge_base

            build_knowledge_base.delay(kinds, str(body["reason"])[:500])
        return _ok({"result": result})

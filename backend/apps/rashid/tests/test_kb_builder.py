"""Spec 05 R2.1: knowledge collections built from platform data, never invented, idempotent, cited."""
from decimal import Decimal
from io import StringIO

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import CommandError, call_command
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import AuditEvent, FeatureFlag
from apps.rashid.brain import kb_builder, knowledge
from apps.rashid.models import KnowledgeDocument

User = get_user_model()


@pytest.fixture(autouse=True)
def _fresh():
    cache.clear()


def _flag(key, on=True):
    FeatureFlag.objects.update_or_create(key=key, defaults={"label": key, "is_enabled": on})
    cache.clear()


def _company(name, verified, **kw):
    from apps.jobs.models import Company

    return Company.objects.create(name=name, slug=name.lower().replace(" ", "-"), is_verified=verified,
                                  industry="technology", size="51-200", headquarters="Cairo, Egypt",
                                  careers_page_url=f"https://{name.lower().replace(' ', '')}.example/careers", **kw)


def _rate(role="Backend Engineer", location="Cairo", level="mid", median="30000"):
    from apps.salary.models import MarketRate

    return MarketRate.objects.create(role=role, location=location, experience_level=level, currency="EGP",
                                     percentile_25=Decimal("20000"), percentile_50=Decimal(median),
                                     percentile_75=Decimal("40000"), percentile_90=Decimal("55000"), sample_size=42)


def _skill(name="Python", name_ar="بايثون", **kw):
    from apps.skills.models import Skill

    return Skill.objects.create(name=name, name_ar=name_ar, description=kw.pop("description", "A programming language."),
                                esco_uri=kw.pop("esco_uri", "http://data.europa.eu/esco/skill/abc"), **kw)


def _docs(kind):
    return KnowledgeDocument.objects.filter(collection__kind=kind)


@pytest.mark.django_db
def test_only_verified_active_companies_get_a_card_and_losing_verification_retires_it():
    good = _company("Acme Labs", True)
    _company("Shady Co", False)
    _company("Closed Co", True, is_active=False)
    out = kb_builder.build(["company_facts"])
    assert out["company_facts"]["created"] == 1
    doc = _docs("company_facts").get()
    assert doc.source_key == f"company:{good.uuid}" and "Acme Labs" in doc.content
    assert "Shady" not in " ".join(_docs("company_facts").values_list("content", flat=True))
    assert "Size: 51-200" in doc.content and "Headquarters: Cairo, Egypt" in doc.content
    assert doc.source_url == "https://acmelabs.example/careers"
    assert knowledge.search("Shady Co") == [] or all("Shady" not in p.text for p in knowledge.search("Shady Co"))
    good.is_verified = False
    good.save()
    assert kb_builder.build(["company_facts"])["company_facts"]["retired"] == 1
    doc.refresh_from_db()
    assert doc.is_active is False and knowledge.search("Acme Labs") == []
    good.is_verified = True
    good.save()
    kb_builder.build(["company_facts"])
    doc.refresh_from_db()
    assert doc.is_active is True  # retired by the builder, so the builder brings it back


@pytest.mark.django_db
def test_rebuild_is_idempotent_and_a_source_change_makes_a_new_version():
    rate = _rate()
    first = kb_builder.build(["salary_data"])["salary_data"]
    assert first["created"] == 2  # EN and AR
    again = kb_builder.build(["salary_data"])["salary_data"]
    assert again == {"created": 0, "updated": 0, "unchanged": 2, "retired": 0, "skipped": {}}
    en = _docs("salary_data").get(language="en")
    assert en.version == 1
    rate.percentile_50 = Decimal("32000")
    rate.save()
    assert kb_builder.build(["salary_data"])["salary_data"]["updated"] == 2
    en.refresh_from_db()
    assert en.version == 2 and "EGP 32,000" in en.content and en.versions.count() == 2


@pytest.mark.django_db
def test_salary_cards_are_labelled_estimates_with_the_source():
    rate = _rate()
    kb_builder.build(["salary_data"])
    en = _docs("salary_data").get(language="en")
    ar = _docs("salary_data").get(language="ar")
    assert en.content.startswith(kb_builder.ESTIMATE_EN) and "Median (estimate): EGP 30,000" in en.content
    assert ar.content.startswith(kb_builder.ESTIMATE_AR)
    assert en.source_key == f"market_rate:{rate.uuid}" and "42 postings" in en.source_label and en.as_of


@pytest.mark.django_db
def test_disabled_documents_are_never_retrieved_and_stay_disabled_after_a_rebuild():
    _skill()
    kb_builder.build(["skills_taxonomy"])
    en = _docs("skills_taxonomy").get(language="en")
    assert knowledge.search("Python programming language")[0].source_key == en.source_key  # cited back
    knowledge.update_document(en, is_active=False)
    assert all(p.document_id != en.pk for p in knowledge.search("Python programming language"))
    kb_builder.build(["skills_taxonomy"])
    en.refresh_from_db()
    assert en.is_active is False  # an admin's off switch wins over a rebuild
    assert all(p.document_id != en.pk for p in knowledge.search("Python programming language"))


@pytest.mark.django_db
def test_skill_cards_use_only_real_fields_and_arabic_only_when_the_source_has_it():
    parent = _skill("Programming", name_ar="", description="", esco_uri="local:programming")
    _skill("Django", name_ar="", description="", esco_uri="local:django", parent=parent)
    _skill("Python", parent=parent)
    kb_builder.build(["skills_taxonomy"])
    docs = _docs("skills_taxonomy")
    assert docs.filter(language="ar").count() == 1  # only Python has an Arabic name
    django = docs.get(title="Skill: Django")
    assert "Description:" not in django.content and "Related skills:" not in django.content  # nothing filled in
    assert django.source_url == ""  # not a web address, so no link is made up
    assert "Broader skill: Programming" in django.content
    py = docs.get(title="Skill: Python")
    assert py.source_url == "http://data.europa.eu/esco/skill/abc" and "ESCO" in py.source_label
    assert "Narrower skills: Django, Python" in docs.get(title="Skill: Programming").content


@pytest.mark.django_db
def test_platform_help_from_live_cms_blocks_only_when_cms_is_on_and_policy_excerpts():
    from apps.core.models_cms import CmsBlock, CmsVersion
    from apps.legal.models import PolicyDocument, PolicyVersion

    block = CmsBlock.objects.create(page="help", key="apply", title="How to apply")
    now = timezone.now()
    CmsVersion.objects.create(block=block, number=1, status=CmsVersion.PUBLISHED, publish_at=now, published_at=now,
                              content_en={"body": "Press Apply on a job.", "cta_url": "https://x.test"},
                              content_ar={"body": "اضغط تقديم على الوظيفة."})
    CmsVersion.objects.create(block=block, number=2, status=CmsVersion.DRAFT, content_en={"body": "DRAFT TEXT"})
    pol = PolicyDocument.objects.create(slug="kb-terms", doc_type="terms", title="Terms")
    PolicyVersion.objects.create(document=pol, version_label="2026.1", locale="en", status="active",
                                 effective_at=now, content_markdown="Para one.\n\nPara two.")
    PolicyVersion.objects.create(document=pol, version_label="2026.0", locale="ar", status="draft",
                                 content_markdown="مسودة")
    _flag("cms_console", False)
    kb_builder.build(["platform_help"])
    assert not _docs("platform_help").filter(source_key__startswith="cms:").exists()
    pdoc = _docs("platform_help").get(source_key="policy:kb-terms")
    assert pdoc.language == "en" and "Para one." in pdoc.content and "/legal/kb-terms" in pdoc.content
    assert not _docs("platform_help").filter(source_key="policy:kb-terms", language="ar").exists()  # draft only

    _flag("cms_console", True)
    kb_builder.build(["platform_help"])
    cms = _docs("platform_help").filter(source_key=f"cms:{block.uuid}")
    assert set(cms.values_list("language", flat=True)) == {"en", "ar"}
    en = cms.get(language="en")
    assert "Press Apply" in en.content and "DRAFT TEXT" not in en.content and "x.test" not in en.content
    assert en.source_label == "CMS block help/apply v1"
    _flag("cms_console", False)
    assert kb_builder.build(["platform_help"])["platform_help"]["retired"] == 2


@pytest.mark.django_db
def test_hand_written_documents_are_never_touched_and_a_sample_run_retires_nothing():
    from apps.rashid.admin_views import ensure_collections
    from apps.rashid.models import KnowledgeCollection

    ensure_collections()
    hand = knowledge.create_document(collection=KnowledgeCollection.objects.get(kind="company_facts"),
                                     title="About our partners", content="Hand written.", language="en")
    _company("Alpha", True)
    _company("Beta", True)
    kb_builder.build(["company_facts"], limit=1)
    kb_builder.build(["company_facts"], limit=1)
    assert _docs("company_facts").exclude(source_key="").count() == 1
    kb_builder.build(["company_facts"])
    hand.refresh_from_db()
    assert hand.is_active and hand.version == 1 and _docs("company_facts").exclude(source_key="").count() == 2


@pytest.mark.django_db
def test_command_and_admin_action_respect_the_switch_and_are_audited():
    _company("Gamma", True)
    with pytest.raises(CommandError):
        call_command("build_rashid_kb", "--kind", "company_facts")
    admin = User.objects.create_user(email="kb-build@example.test", password=None, role="admin", is_superuser=True)
    c = APIClient()
    c.force_authenticate(admin)
    url = "/api/v1/rashid/admin/knowledge/build/"
    assert c.post(url, {"reason": "fill"}, format="json").status_code == 403
    _flag(kb_builder.FLAG_KEY, True)
    out = StringIO()
    call_command("build_rashid_kb", "--kind", "company_facts", stdout=out)
    assert '"created": 1' in out.getvalue()
    assert c.post(url, {}, format="json").status_code == 400  # reason required
    assert c.post(url, {"kinds": ["nope"], "reason": "x"}, format="json").status_code == 400
    r = c.post(url, {"kinds": ["company_facts"], "reason": "refresh"}, format="json")
    assert r.status_code == 200, r.content
    assert r.json()["data"]["result"]["company_facts"]["unchanged"] == 1
    assert AuditEvent.objects.filter(action="rashid.kb.build").count() == 2
    plain = User.objects.create_user(email="kb-plain@example.test", password=None)
    c.force_authenticate(plain)
    assert c.post(url, {"reason": "x"}, format="json").status_code == 403
    listing = APIClient()
    listing.force_authenticate(admin)
    rows = [d for col in listing.get("/api/v1/rashid/admin/knowledge/").json()["data"]["collections"]
            for d in col["documents"] if d["built"]]
    assert rows and rows[0]["source_key"].startswith("company:") and rows[0]["retired"] is False


def _admin_client():
    admin = User.objects.create_user(email="kb-build2@example.test", password=None, role="admin", is_superuser=True)
    c = APIClient()
    c.force_authenticate(admin)
    return c


@pytest.mark.django_db
def test_the_endpoint_builds_only_a_sample_and_a_full_build_is_queued_as_a_task(monkeypatch):
    from unittest.mock import patch

    _flag(kb_builder.FLAG_KEY, True)
    _company("Eps", True)
    _company("Zeta", True)
    monkeypatch.setattr(kb_builder, "SAMPLE_LIMIT", 1)
    c = _admin_client()
    url = "/api/v1/rashid/admin/knowledge/build/"
    r = c.post(url, {"kinds": ["company_facts"], "reason": "sample"}, format="json")
    assert r.status_code == 200 and r.json()["data"]["result"]["company_facts"]["created"] == 1
    assert _docs("company_facts").exclude(source_key="").count() == 1
    with patch("apps.rashid.tasks.build_knowledge_base.delay") as delay:
        r = c.post(url, {"kinds": ["company_facts"], "reason": "all", "full": True}, format="json")
    assert r.status_code == 200 and r.json()["data"]["result"] == {"queued": ["company_facts"]}
    assert delay.called and _docs("company_facts").exclude(source_key="").count() == 1  # nothing built in the request


@pytest.mark.django_db
def test_the_task_builds_everything_when_the_switch_is_on_and_does_nothing_when_off():
    from apps.rashid.tasks import build_knowledge_base

    _company("Eta", True)
    _company("Theta", True)
    assert build_knowledge_base(["company_facts"]) == {"skipped": "feature_disabled"}
    _flag(kb_builder.FLAG_KEY, True)
    assert build_knowledge_base(["company_facts"], "nightly")["company_facts"]["created"] == 2
    assert AuditEvent.objects.filter(action="rashid.kb.build").count() == 1


@pytest.mark.django_db
def test_a_concurrent_build_clash_skips_the_card_instead_of_a_500(monkeypatch):
    from django.db import IntegrityError

    _company("Iota", True)

    def clash(*a, **k):
        raise IntegrityError("duplicate key")

    monkeypatch.setattr(knowledge, "create_document", clash)
    out = kb_builder.build(["company_facts"])["company_facts"]
    assert out["created"] == 0 and out["skipped"] == {"conflict": 1}


@pytest.mark.django_db
def test_a_missing_percentile_leaves_the_line_out_and_does_not_abort_the_kind():
    card = None
    rate = _rate()
    rate.percentile_75 = None
    rate.percentile_90 = None
    from unittest.mock import patch

    with patch("apps.salary.models.MarketRate.objects") as objs:
        objs.order_by.return_value = [rate]
        card = list(kb_builder.salary_cards())
    assert len(card) == 2 and "Median (estimate): EGP 30,000" in card[0].content
    assert "25th to 75th" not in card[0].content and "90th" not in card[0].content


@pytest.mark.django_db
def test_a_document_an_admin_switched_off_is_not_re_enabled_when_its_source_returns():
    company = _company("Delta", True)
    kb_builder.build(["company_facts"])
    doc = _docs("company_facts").get()
    knowledge.update_document(doc, is_active=False)  # the admin's switch
    company.is_verified = False
    company.save()
    assert kb_builder.build(["company_facts"])["company_facts"]["retired"] == 0  # already off: not the builder's
    company.is_verified = True
    company.save()
    kb_builder.build(["company_facts"])
    doc.refresh_from_db()
    assert doc.is_active is False

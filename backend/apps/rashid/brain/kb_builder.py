"""
Build Rashid's knowledge-base collections from data already in the database (spec 05 R2.1).

Nothing is invented: every sentence is a field of a real record, and every document cites its record
(`source_key`, `source_label`, `source_url`, `as_of`).

Collections
- skills_taxonomy  one card per skill (apps.skills.Skill, ESCO fields when present), EN, plus AR when the skill
                   has an Arabic name.
- salary_data      one card per apps.salary.MarketRate, labelled as an estimate.
- company_facts    one card per VERIFIED, active company (apps.jobs.Company.is_verified). Unverified companies
                   are never included, and a company that loses verification has its card retired.
- platform_help    the live version of each CMS block (only while `cms_console` is on), per language, and an
                   excerpt of each active legal policy version, per locale, with a link to the full text.

Rebuild rules (idempotent)
- The text is hashed. Same hash: nothing changes. New hash: a new document version (old text kept).
- A document an admin switched off stays off; a rebuild never re-enables it.
- A source that no longer qualifies (deleted skill, unverified company, unpublished block) has its ACTIVE document
  retired: switched off and marked (source_hash = RETIRED), so it comes back on its own if the source qualifies
  again. A document that was already off (an admin did it) is not marked, so it is never re-enabled.
- Hand-written documents (no `source_key`) are never touched.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from django.db import IntegrityError, transaction

from apps.rashid.brain import knowledge
from apps.rashid.models import KnowledgeCollection, KnowledgeDocument

FLAG_KEY = "rashid_kb_builder"
KINDS = ("skills_taxonomy", "salary_data", "company_facts", "platform_help")
RETIRED = "retired"
SAMPLE_LIMIT = 50  # records per collection for a build started from an HTTP request; a full build is a task or command
LEGAL_EXCERPT_CHARS = 1500
ESTIMATE_EN = "Estimate based on job postings; actual pay varies."
ESTIMATE_AR = "تقدير مبني على إعلانات الوظائف، والراتب الفعلي قد يختلف."


@dataclass
class Card:
    source_key: str
    language: str
    title: str
    content: str
    source_label: str
    source_url: str = ""
    as_of: object = None


@dataclass
class Result:
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    retired: int = 0
    skipped: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"created": self.created, "updated": self.updated, "unchanged": self.unchanged,
                "retired": self.retired, "skipped": self.skipped}


def _hash(card: Card) -> str:
    raw = "\x1f".join([card.title, card.content, card.source_label, card.source_url, str(card.as_of or "")])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _lines(*pairs) -> str:
    """'Label: value' lines for the values that exist. Empty values are left out, never filled in."""
    return "\n".join(f"{k}: {v}" for k, v in pairs if v not in (None, "", []))


def _money(currency: str, value, with_currency: bool = True) -> str:
    """'EGP 30,000', or '' when the value is missing (a null percentile never aborts a build)."""
    if value is None:
        return ""
    return f"{currency} {value:,.0f}" if with_currency else f"{value:,.0f}"


def _abs_url(url: str) -> str:
    return url if isinstance(url, str) and url.startswith(("http://", "https://")) else ""


# ── sources ─────────────────────────────────────────────────────────────

def skill_cards(limit: int | None = None):
    from apps.skills.models import Skill

    qs = Skill.objects.select_related("parent").order_by("name")
    if limit:
        qs = qs[:limit]
    for s in qs:
        related = list(s.outgoing_relationships.select_related("to_skill").values_list("to_skill__name", flat=True)[:5])
        children = list(s.children.values_list("name", flat=True)[:5])
        ref = f"Skill {s.uuid}" + (f" (ESCO {s.esco_uri})" if s.esco_uri else "")
        url = _abs_url(s.esco_uri or "")
        en = _lines(
            ("Skill", s.name), ("Type", s.get_type_display() if s.type else ""),
            ("Category", s.get_category_display() if s.category else ""), ("Description", s.description),
            ("Broader skill", s.parent.name if s.parent_id else ""), ("Narrower skills", ", ".join(children)),
            ("Related skills", ", ".join(related)), ("ESCO", s.esco_uri),
        )
        yield Card(f"skill:{s.uuid}", "en", f"Skill: {s.name}", en, ref, url)
        if s.name_ar:
            ar = _lines(("المهارة", s.name_ar), ("الاسم بالإنجليزية", s.name),
                        ("المهارة الأشمل", (s.parent.name_ar or s.parent.name) if s.parent_id else ""),
                        ("ESCO", s.esco_uri))
            yield Card(f"skill:{s.uuid}", "ar", f"مهارة: {s.name_ar}", ar, ref, url)


def salary_cards(limit: int | None = None):
    from apps.salary.models import MarketRate

    qs = MarketRate.objects.order_by("role", "location", "experience_level")
    if limit:
        qs = qs[:limit]
    for r in qs:
        level = r.get_experience_level_display()
        as_of = r.data_last_updated.date() if r.data_last_updated else None
        ref = f"MarketRate {r.uuid} ({r.sample_size} postings)"
        p25, p50, p75, p90 = (_money(r.currency, v) for v in
                              (r.percentile_25, r.percentile_50, r.percentile_75, r.percentile_90))
        p25_75 = f"{p25} to {_money(r.currency, r.percentile_75, False)}" if p25 and p75 else ""
        ar_range = f"{p25} - {_money(r.currency, r.percentile_75, False)}" if p25 and p75 else ""
        en = (f"{ESTIMATE_EN}\n" + _lines(
            ("Role", r.role), ("Location", r.location), ("Experience", level),
            ("Median (estimate)", p50), ("25th to 75th percentile (estimate)", p25_75),
            ("90th percentile (estimate)", p90), ("Based on", f"{r.sample_size} job postings"),
        ))
        yield Card(f"market_rate:{r.uuid}", "en", f"Salary estimate: {r.role}, {r.location}, {r.experience_level}",
                   en, ref, "", as_of)
        ar = (f"{ESTIMATE_AR}\n" + _lines(
            ("الوظيفة", r.role), ("المكان", r.location), ("الخبرة", level),
            ("الوسيط (تقدير)", p50), ("من المئين 25 إلى 75 (تقدير)", ar_range), ("المئين 90 (تقدير)", p90),
            ("عدد الإعلانات", r.sample_size),
        ))
        yield Card(f"market_rate:{r.uuid}", "ar", f"تقدير راتب: {r.role}، {r.location}", ar, ref, "", as_of)


def company_cards(limit: int | None = None):
    from apps.jobs.models import Company, Job

    qs = Company.objects.filter(is_verified=True, is_active=True).order_by("name")
    if limit:
        qs = qs[:limit]
    for c in qs:
        hiring = list(Job.objects.filter(company=c, status="active").exclude(location="")
                      .order_by("location").values_list("location", flat=True).distinct()[:5])
        en = _lines(
            ("Company", c.name), ("Industry", c.get_industry_display() if c.industry else ""), ("Size", c.size),
            ("Headquarters", c.headquarters), ("Hiring locations (current jobs)", ", ".join(hiring)),
            ("Careers page", c.careers_page_url), ("Website", c.website), ("Verified", "yes, by the platform"),
        )
        yield Card(f"company:{c.uuid}", "en", f"Company: {c.name}", en, f"Company {c.uuid} (verified)",
                   _abs_url(c.careers_page_url or c.website or ""), c.updated_at.date() if c.updated_at else None)


def _flatten(node) -> list[str]:
    from apps.core.cms import LINK_KEYS

    out: list[str] = []
    if isinstance(node, dict):
        for k, v in node.items():
            if k in LINK_KEYS:
                continue
            out.extend(_flatten(v))
    elif isinstance(node, list):
        for v in node:
            out.extend(_flatten(v))
    elif isinstance(node, str) and node.strip():
        out.append(node.strip())
    return out


def _excerpt(markdown: str, limit: int = LEGAL_EXCERPT_CHARS) -> str:
    text = re.sub(r"\n{3,}", "\n\n", markdown or "").strip()
    if len(text) <= limit:
        return text
    cut = text.rfind("\n\n", 0, limit)
    return text[: cut if cut > limit // 2 else limit].rstrip()


def help_cards(limit: int | None = None):
    from apps.core import flags
    from apps.core.cms import live_version
    from apps.core.models_cms import CmsBlock
    from apps.legal.models import PolicyDocument, PolicyVersion

    if flags.is_enabled("cms_console", default=False):
        for b in CmsBlock.objects.order_by("page", "key"):
            v = live_version(b)
            if v is None:
                continue
            for lang in ("en", "ar"):
                parts = _flatten(getattr(v, f"content_{lang}") or {})
                if not parts:
                    continue
                title = b.title or f"{b.page} / {b.key}"
                yield Card(f"cms:{b.uuid}", lang, title, "\n".join(parts),
                           f"CMS block {b.page}/{b.key} v{v.number}", "",
                           (v.publish_at or v.published_at).date() if (v.publish_at or v.published_at) else None)
    for d in PolicyDocument.objects.filter(is_active=True).order_by("slug"):
        for locale in ("en", "ar"):
            v = (d.versions.filter(status=PolicyVersion.Status.ACTIVE, locale=locale)
                 .order_by("-effective_at").first())
            if v is None or not (v.content_markdown or "").strip():
                continue
            note = ("Excerpt. Full text: /legal/" if locale == "en" else "مقتطف. النص الكامل: /legal/") + d.slug
            yield Card(f"policy:{d.slug}", locale, d.title, f"{_excerpt(v.content_markdown)}\n\n{note}",
                       f"Policy {d.slug} version {v.version_label} ({locale})", "",
                       v.effective_at.date() if v.effective_at else None)


SOURCES = {
    "skills_taxonomy": skill_cards,
    "salary_data": salary_cards,
    "company_facts": company_cards,
    "platform_help": help_cards,
}
PREFIXES = {
    "skills_taxonomy": ("skill:",),
    "salary_data": ("market_rate:",),
    "company_facts": ("company:",),
    "platform_help": ("cms:", "policy:"),
}


# ── build ───────────────────────────────────────────────────────────────

def _upsert(col: KnowledgeCollection, card: Card, user, res: Result) -> None:
    h = _hash(card)
    doc = KnowledgeDocument.objects.filter(source_key=card.source_key, language=card.language).first()
    fields = {"title": card.title[:200], "content": card.content, "source_label": card.source_label[:200],
              "source_url": card.source_url[:500], "as_of": card.as_of}
    if doc is None:
        knowledge.create_document(collection=col, user=user, language=card.language, source_key=card.source_key,
                                  source_hash=h, **fields)
        res.created += 1
        return
    was_retired = doc.source_hash == RETIRED
    if doc.source_hash == h and doc.collection_id == col.pk:
        res.unchanged += 1
        return
    if was_retired:
        fields["is_active"] = True  # the builder switched it off, so the builder may switch it back on
    knowledge.update_document(doc, user=user, collection=col, source_hash=h, **fields)
    res.updated += 1


def build(kinds=None, *, user=None, limit: int | None = None) -> dict:
    """Build the named collections (default all). Returns counts per collection."""
    from apps.rashid.admin_views import ensure_collections

    ensure_collections()
    out = {}
    for kind in (kinds or KINDS):
        if kind not in SOURCES:
            raise ValueError(f"Unknown collection: {kind}")
        col = KnowledgeCollection.objects.get(kind=kind)
        res = Result()
        seen: set[tuple[str, str]] = set()
        with transaction.atomic():
            for card in SOURCES[kind](limit):
                if not card.content.strip():
                    res.skipped["empty"] = res.skipped.get("empty", 0) + 1
                    continue
                seen.add((card.source_key, card.language))
                try:
                    with transaction.atomic():  # a savepoint: a concurrent build's unique-constraint clash skips one card
                        _upsert(col, card, user, res)
                except IntegrityError:
                    res.skipped["conflict"] = res.skipped.get("conflict", 0) + 1
            if not limit:  # a partial run must not retire what it did not look at
                stale = KnowledgeDocument.objects.filter(collection=col).exclude(source_key="")
                for doc in stale:
                    if (doc.source_key, doc.language) in seen or doc.source_hash == RETIRED:
                        continue
                    if not doc.is_active:
                        continue  # an admin switched it off: it carries no RETIRED marker, so it never comes back on
                    if not doc.source_key.startswith(PREFIXES[kind]):
                        continue
                    doc.is_active = False
                    doc.source_hash = RETIRED
                    doc.save(update_fields=["is_active", "source_hash", "updated_at"])
                    res.retired += 1
        out[kind] = res.as_dict()
    return out

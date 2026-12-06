"""Company merge candidates and the merge itself (spec 03 company identity).

Candidates (read-only, nothing is changed here):
  same_domain      two Company rows with the same normalized domain, or a Company whose domain equals a domain
                   recorded on another Company's resolution identities
  same_board_slug  the same ATS board slug (ATS suffix stripped) seen on two different Companies
A candidate pair is (keep, duplicate): the row with more jobs (then the older row) is kept.

merge() moves the duplicate's jobs, ATS tenant identities, aliases and open identity conflicts to the kept
Company, adds the duplicate's name and domain as aliases, and sets `merged_into` on the duplicate. The
duplicate row is never deleted. It refuses when the duplicate has any other related data (employer profile,
claims, enrichments, ...), so nothing is orphaned silently.
"""
from __future__ import annotations

from collections import defaultdict

from django.db import transaction
from django.db.models import Count

from .company_resolution import _strip_ats_suffix, normalize_domain, normalize_name_key
from .models import Company, CompanyAlias, CompanyIdentityConflict, CompanyResolutionIdentity, Job

MOVED_RELATIONS = {"jobs", "resolution_identities", "aliases", "identity_conflicts", "identity_conflicts_other",
                   "merged_duplicates"}


class MergeRefused(Exception):
    def __init__(self, code: str, message: str):
        self.code, self.message = code, message
        super().__init__(message)


def canonical(company: Company) -> Company:
    """Follow merged_into to the surviving Company (bounded, loop-safe)."""
    seen = set()
    while company.merged_into_id and company.pk not in seen:
        seen.add(company.pk)
        company = company.merged_into
    return company


def _pair(a: Company, b: Company, counts: dict) -> tuple:
    ka, kb = (-counts.get(a.pk, 0), a.created_at), (-counts.get(b.pk, 0), b.created_at)
    return (a, b) if ka <= kb else (b, a)


def find_candidates() -> list[dict]:
    live = Company.objects.filter(merged_into__isnull=True)
    counts = dict(Job.objects.values_list("company").annotate(n=Count("id")))
    by_domain: dict[str, set] = defaultdict(set)
    by_slug: dict[str, set] = defaultdict(set)
    companies = {c.pk: c for c in live}
    for c in companies.values():
        d = normalize_domain(c.domain)
        if d:
            by_domain[d].add(c.pk)
    for ident in CompanyResolutionIdentity.objects.filter(company__merged_into__isnull=True):
        if ident.company_id not in companies:
            continue
        d = normalize_domain(ident.domain)
        if d:
            by_domain[d].add(ident.company_id)
        slug = _strip_ats_suffix(ident.tenant_slug)
        if slug:
            by_slug[slug].add(ident.company_id)
    pairs: dict[tuple, dict] = {}
    for reason, groups in (("same_domain", by_domain), ("same_board_slug", by_slug)):
        for key, ids in groups.items():
            ids = sorted(ids)
            for i, x in enumerate(ids):
                for y in ids[i + 1:]:
                    keep, dupe = _pair(companies[x], companies[y], counts)
                    row = pairs.setdefault((keep.pk, dupe.pk), {
                        "keep": keep, "duplicate": dupe, "reasons": [], "keep_jobs": counts.get(keep.pk, 0),
                        "duplicate_jobs": counts.get(dupe.pk, 0)})
                    row["reasons"].append({"reason": reason, "value": key})
    return sorted(pairs.values(), key=lambda r: -(r["keep_jobs"] + r["duplicate_jobs"]))


def _blocking_relations(dupe: Company) -> list[str]:
    out = []
    for rel in dupe._meta.related_objects:
        name = rel.get_accessor_name()
        if name in MOVED_RELATIONS or rel.many_to_many:
            continue
        try:
            if rel.related_model._default_manager.filter(**{rel.field.name: dupe}).exists():
                out.append(name)
        except Exception:  # noqa: BLE001 - a relation we cannot inspect blocks the merge
            out.append(name)
    return out


def merge(dupe: Company, keep: Company) -> dict:
    """Merge `dupe` into `keep` in one transaction. Returns the moved ids (for the audit row)."""
    if dupe.pk == keep.pk:
        raise MergeRefused("same_company", "Choose two different companies.")
    with transaction.atomic():
        dupe = Company.objects.select_for_update().get(pk=dupe.pk)
        keep = Company.objects.select_for_update().get(pk=keep.pk)
        if dupe.merged_into_id:
            raise MergeRefused("already_merged", "This company was already merged.")
        if canonical(keep).pk == dupe.pk or keep.merged_into_id:
            raise MergeRefused("target_merged", "The company to keep is itself merged or points back.")
        blocking = _blocking_relations(dupe)
        if blocking:
            raise MergeRefused("has_related_data", "The duplicate still has related data: " + ", ".join(blocking))
        job_ids = list(Job.objects.filter(company=dupe).values_list("pk", flat=True))
        Job.objects.filter(pk__in=job_ids).update(company=keep)
        ident_ids = list(CompanyResolutionIdentity.objects.filter(company=dupe).values_list("pk", flat=True))
        CompanyResolutionIdentity.objects.filter(pk__in=ident_ids).update(company=keep)
        alias_ids = list(CompanyAlias.objects.filter(company=dupe).values_list("pk", flat=True))
        CompanyAlias.objects.filter(pk__in=alias_ids).update(company=keep)
        made = []
        for kind, value in (("name", normalize_name_key(dupe.name)),
                            ("domain", normalize_domain(dupe.domain) if normalize_domain(dupe.domain) != normalize_domain(keep.domain) else "")):
            if value:
                a, created = CompanyAlias.objects.get_or_create(kind=kind, value=value, defaults={"company": keep})
                if created:
                    made.append(a.pk)
        for c in CompanyIdentityConflict.objects.filter(status="open"):
            if dupe.pk in (c.company_id, c.other_company_id) and keep.pk in (c.company_id, c.other_company_id):
                c.status, c.resolved_note = "linked", "merged"
                c.save(update_fields=["status", "resolved_note", "updated_at"])
        dupe.merged_into = keep
        dupe.save(update_fields=["merged_into", "updated_at"])
        return {"duplicate": str(dupe.uuid), "kept": str(keep.uuid), "job_ids": job_ids,
                "identity_ids": ident_ids, "moved_alias_ids": alias_ids, "new_alias_ids": made}

"""Admin control of the aggregator blocklist (`verification.BlockedDomain`).

List, add, deactivate and reactivate a blocked domain from the console, each change with a reason and an audit row
(`blocklist.add`, `blocklist.deactivate`, `blocklist.activate`). Rows are never deleted. A brand wildcard such as `indeed.*` blocks every country domain of that brand.
The matching code is `verification.models.is_blocked_domain`. Permission: `sources.view` to read, `sources.manage` to
change. Not behind the control-center switch: the blocklist must always be manageable.

Guard rails: an entry must look like a domain, must not be a bare public suffix or a one-label name, and must not
cover an approved ATS host or a known ATS host, so a typo cannot block every Greenhouse or Lever job.
"""
from __future__ import annotations

import re

from django.db import transaction
from rest_framework import status
from rest_framework.views import APIView

from apps.core import rbac
from apps.core.audit import record_strict
from apps.core.role_views import _audit_down, _AuditWriteFailed, _body, _fail, _ok

_ENTRY = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:[a-z]{2,24}|\*)$")
PAGE_SIZE = 100


CATEGORIES = ("Job aggregator", "Regional aggregator", "Classifieds with job listings", "Professional network",
              "Social media")
OTHER = "Other"


def split_reason(reason: str) -> tuple[str, str]:
    """(category, note) from the stored reason. New rows are "<category>: <note>"; older rows start with the
    category ("Job aggregator (Master Resource Directive)"); anything else is "Other"."""
    text = (reason or "").strip()
    for cat in CATEGORIES:
        if text.lower().startswith(cat.lower()):
            rest = text[len(cat):].lstrip(" :-")
            return cat, rest
    return OTHER, text


def _last_changes(domains: list[str]) -> dict:
    """Newest blocklist audit row per domain: who changed it, when, why. One query for the whole page."""
    from apps.core.models import AuditEvent

    out: dict = {}
    rows = (AuditEvent.objects.filter(action__startswith="blocklist.", target__in=[f"blocked_domain:{d}" for d in domains])
            .order_by("-created_at").values("target", "action", "actor_email", "created_at", "reason"))
    for r in rows:
        out.setdefault(r["target"].removeprefix("blocked_domain:"), r)
    return out


def _row(b, last: dict | None = None) -> dict:
    cat, note = split_reason(b.reason)
    last = (last or {}).get(b.domain) or {}
    return {"uuid": str(b.uuid), "domain": b.domain, "reason": b.reason, "category": cat, "note": note,
            "is_active": b.is_active, "wildcard": b.domain.endswith(".*"),
            "added_by": getattr(b.added_by, "email", "") or "", "created_at": b.created_at,
            "last_action": (last.get("action") or "").removeprefix("blocklist."),
            "last_by": last.get("actor_email") or "", "last_at": last.get("created_at"),
            "last_reason": last.get("reason") or ""}


def _ats_conflict(entry: str) -> str:
    """Name of an ATS host the entry would block, or "" when none."""
    from apps.scraper.pipeline.employer_resolver import ATS_HOSTS
    from apps.verification.models import ApprovedATS, _matches_brand, _normalize_host

    hosts = list(ATS_HOSTS) + list(ApprovedATS.objects.filter(is_active=True).values_list("domain", flat=True))
    for raw in hosts:
        h = _normalize_host(raw)
        if not h:
            continue
        if entry.endswith(".*"):
            if _matches_brand(h, entry[:-2]):
                return h
        elif h == entry or h.endswith("." + entry):
            return h
        elif entry.endswith("." + h) and entry.count(".") - h.count(".") == 1:
            return h  # a first-level host of an ATS (boards.greenhouse.io, jobs.lever.co, acme.recruitee.com)
    return ""


class BlockedDomainListCreateView(APIView):
    permission_classes = [rbac.HasAdminPermission("sources.view")]

    def get_permissions(self):
        if self.request.method == "POST":
            return [rbac.HasAdminPermission("sources.manage")()]
        return super().get_permissions()

    def get(self, request):
        from apps.verification.models import BlockedDomain

        qs = BlockedDomain.objects.select_related("added_by").order_by("domain")
        q = (request.query_params.get("q") or "").strip().lower()
        if q:
            qs = qs.filter(domain__icontains=q)
        cat = (request.query_params.get("category") or "").strip()
        if cat == OTHER:
            for known in CATEGORIES:
                qs = qs.exclude(reason__istartswith=known)
        elif cat in CATEGORIES:
            qs = qs.filter(reason__istartswith=cat)
        state = request.query_params.get("active")
        if state in ("0", "1"):
            qs = qs.filter(is_active=state == "1")
        try:
            page = max(int(request.query_params.get("page", 1)), 1)
        except ValueError:
            page = 1
        size = PAGE_SIZE
        try:
            size = min(max(int(request.query_params.get("page_size", PAGE_SIZE)), 1), PAGE_SIZE)
        except ValueError:
            pass
        rows = list(qs[(page - 1) * size: page * size])
        last = _last_changes([b.domain for b in rows])
        return _ok({"count": qs.count(), "page": page, "page_size": size, "categories": [*CATEGORIES, OTHER],
                    "results": [_row(b, last) for b in rows]})

    def post(self, request):
        from apps.verification.models import BlockedDomain, _normalize_host, clear_blocked_cache

        body = _body(request)
        reason = str(body.get("reason") or "").strip()
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        category, note = str(body.get("category") or "").strip(), str(body.get("note") or "").strip()
        if category and category not in (*CATEGORIES, OTHER):
            return _fail("Choose one of the listed categories.", "bad_category", status.HTTP_400_BAD_REQUEST, "category")
        stored = f"{category}: {note or reason}" if category else reason
        raw = str(body.get("domain") or "").strip().lower()
        entry = _normalize_host(raw)
        if not _ENTRY.match(entry):
            return _fail("Enter a domain such as example.com, or a brand such as example.*", "bad_domain",
                         status.HTTP_400_BAD_REQUEST, "domain")
        if entry.count(".") < 1 or entry in ("co.uk", "com.eg", "com.sa", "co.ae", "gov.eg"):
            return _fail("That is a public suffix, not a company domain.", "bad_domain", status.HTTP_400_BAD_REQUEST, "domain")
        existing = BlockedDomain.objects.filter(domain=entry).first()
        if existing is not None:
            msg = "This domain is already listed." if existing.is_active else \
                "This domain is listed but switched off. Activate it instead."
            return _fail(msg, "duplicate" if existing.is_active else "inactive_exists", status.HTTP_409_CONFLICT, "domain")
        hit = _ats_conflict(entry)
        if hit:
            return _fail(f"This would block an approved employer ATS host ({hit}).", "ats_conflict",
                         status.HTTP_409_CONFLICT, "domain")
        try:
            with transaction.atomic():
                b = BlockedDomain.objects.create(domain=entry, reason=stored[:1000], is_active=True,
                                                 added_by=request.user if request.user.is_authenticated else None)
                record_strict(request=request, action="blocklist.add", target=f"blocked_domain:{entry}",
                              status_code=201, reason=reason[:500], after={"domain": entry, "category": category or OTHER})
        except _AuditWriteFailed:
            return _audit_down()
        clear_blocked_cache()
        return _ok(_row(b, _last_changes([b.domain])), status.HTTP_201_CREATED)


class _SetActive(APIView):
    """POST {reason}: switches an entry off or on. Rows are never deleted; the audit row keeps who and why."""

    permission_classes = [rbac.HasAdminPermission("sources.manage")]
    active = False
    action = ""

    def post(self, request, entry_uuid):
        from apps.verification.models import BlockedDomain, clear_blocked_cache

        reason = str(_body(request).get("reason") or "").strip()
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        try:
            with transaction.atomic():
                b = BlockedDomain.objects.select_for_update().filter(uuid=entry_uuid).first()
                if b is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                if b.is_active is self.active:
                    return _fail("Already " + ("active." if self.active else "inactive."), "no_change",
                                 status.HTTP_409_CONFLICT)
                if self.active:
                    hit = _ats_conflict(b.domain)
                    if hit:
                        return _fail(f"This would block an approved employer ATS host ({hit}).", "ats_conflict",
                                     status.HTTP_409_CONFLICT)
                b.is_active = self.active
                b.save(update_fields=["is_active", "updated_at"])
                record_strict(request=request, action=self.action, target=f"blocked_domain:{b.domain}",
                              status_code=200, reason=reason[:500],
                              before={"domain": b.domain, "is_active": not self.active},
                              after={"domain": b.domain, "is_active": self.active})
        except _AuditWriteFailed:
            return _audit_down()
        clear_blocked_cache()
        return _ok(_row(b, _last_changes([b.domain])))


class BlockedDomainDeactivateView(_SetActive):
    """Stops blocking a domain (is_active False). The row stays."""

    active, action = False, "blocklist.deactivate"


class BlockedDomainActivateView(_SetActive):
    active, action = True, "blocklist.activate"

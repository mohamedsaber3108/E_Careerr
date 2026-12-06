"""Admin control of the aggregator blocklist (`verification.BlockedDomain`).

List, add and remove a blocked domain from the console, each change with a reason and an audit row
(`blocklist.add`, `blocklist.remove`). A brand wildcard such as `indeed.*` blocks every country domain of that brand.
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


def _row(b) -> dict:
    return {"uuid": str(b.uuid), "domain": b.domain, "reason": b.reason, "is_active": b.is_active,
            "wildcard": b.domain.endswith(".*"), "added_by": getattr(b.added_by, "email", "") or "",
            "created_at": b.created_at}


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
        try:
            page = max(int(request.query_params.get("page", 1)), 1)
        except ValueError:
            page = 1
        return _ok({"count": qs.count(), "page": page, "page_size": PAGE_SIZE,
                    "results": [_row(b) for b in qs[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]]})

    def post(self, request):
        from apps.verification.models import BlockedDomain, _normalize_host, clear_blocked_cache

        body = _body(request)
        reason = str(body.get("reason") or "").strip()
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        raw = str(body.get("domain") or "").strip().lower()
        entry = _normalize_host(raw)
        if not _ENTRY.match(entry):
            return _fail("Enter a domain such as example.com, or a brand such as example.*", "bad_domain",
                         status.HTTP_400_BAD_REQUEST, "domain")
        if entry.count(".") < 1 or entry in ("co.uk", "com.eg", "com.sa", "co.ae", "gov.eg"):
            return _fail("That is a public suffix, not a company domain.", "bad_domain", status.HTTP_400_BAD_REQUEST, "domain")
        if BlockedDomain.objects.filter(domain=entry).exists():
            return _fail("This domain is already listed.", "duplicate", status.HTTP_409_CONFLICT, "domain")
        hit = _ats_conflict(entry)
        if hit:
            return _fail(f"This would block an approved employer ATS host ({hit}).", "ats_conflict",
                         status.HTTP_409_CONFLICT, "domain")
        try:
            with transaction.atomic():
                b = BlockedDomain.objects.create(domain=entry, reason=reason[:1000], is_active=True,
                                                 added_by=request.user if request.user.is_authenticated else None)
                record_strict(request=request, action="blocklist.add", target=f"blocked_domain:{entry}",
                              status_code=201, reason=reason[:500], after={"domain": entry})
        except _AuditWriteFailed:
            return _audit_down()
        clear_blocked_cache()
        return _ok(_row(b), status.HTTP_201_CREATED)


class BlockedDomainDetailView(APIView):
    """DELETE {reason}: removes an entry (the audit row keeps what it was)."""

    permission_classes = [rbac.HasAdminPermission("sources.manage")]

    def delete(self, request, entry_uuid):
        from apps.verification.models import BlockedDomain, clear_blocked_cache

        reason = str(_body(request).get("reason") or request.query_params.get("reason") or "").strip()
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        try:
            with transaction.atomic():
                b = BlockedDomain.objects.select_for_update().filter(uuid=entry_uuid).first()
                if b is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                before = {"domain": b.domain, "reason": b.reason, "is_active": b.is_active}
                b.delete()
                record_strict(request=request, action="blocklist.remove", target=f"blocked_domain:{before['domain']}",
                              status_code=200, reason=reason[:500], before=before)
        except _AuditWriteFailed:
            return _audit_down()
        clear_blocked_cache()
        return _ok({"removed": before["domain"]})

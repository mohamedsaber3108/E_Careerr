"""
03-scraping tasks 1-3 and 10: the Source console API (registry, controls, queue, alerts, analytics).

Mounted under /admin-api/scraping/ (see admin_urls.py). Behind the feature flag
`scraper_control_center` (default OFF). Every write checks a catalogue permission on the server,
writes its audit row with record_strict in the same transaction (503 when the row cannot be written),
and the sensitive ones (backfill, stop all) also need a step-up code.

The activation guard is the one from PR 94 (`apps.scraper.compliance.assert_can_activate`); it is
reused here, not copied. Stop all flips the global `scraping` switch that every scrape task already reads.
"""
from __future__ import annotations

import logging
from urllib.parse import urlsplit

from croniter import croniter
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify
from rest_framework import serializers, status
from rest_framework.views import APIView

from apps.accounts.mfa import RequiresStepUp
from apps.core import rbac
from apps.core.audit import record_strict
from apps.core.flags import FeatureEnabled
from apps.core.role_views import _audit_down, _AuditWriteFailed, _body, _fail, _ok

logger = logging.getLogger(__name__)

FLAG = "scraper_control_center"
GATE = FeatureEnabled(FLAG, default=False)
MAX_BACKFILL = 50
PAGE_SIZE = 25

EDITABLE = (
    "name", "url", "source_kind", "ats_platform", "connector_version", "permitted_scope", "categories",
    "locations", "languages", "max_jobs_per_run", "max_jobs_per_day", "max_jobs_per_week", "schedule_cron",
    "retry_max", "rate_limit_override", "crawl_delay_seconds", "country", "region", "notes",
    "compliance_note", "terms_review_status", "legal_review_status",
)


def _source_status(s) -> str:
    if s.archived_at:
        return "archived"
    return "active" if s.is_active else "paused"


def source_row(s) -> dict:
    row = {
        "uuid": str(s.uuid), "name": s.name, "slug": s.slug, "url": s.url,
        "domain": urlsplit(s.url or "").netloc, "status": _source_status(s),
        "lifecycle_state": s.lifecycle_state, "last_run_at": s.last_run_at, "last_run_status": s.last_run_status,
        "last_success_at": s.last_success_at, "error_count": s.error_count, "last_error": s.last_error[:300],
        "jobs_found_last_run": s.jobs_found_last_run, "jobs_added_last_run": s.jobs_added_last_run,
        "robots_allowed": s.robots_allowed, "robots_checked_at": s.robots_checked_at,
    }
    if s.pk:
        row["next_run_at"] = _next_run(s)
    for f in EDITABLE:
        if f not in row:
            row[f] = getattr(s, f)
    return row


class SourceInput(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    url = serializers.URLField(max_length=300)
    source_kind = serializers.ChoiceField(
        choices=["ats_board", "careers_page", "feed_api", "partner", "aggregator", "manual_import"], allow_blank=True)
    ats_platform = serializers.CharField(max_length=30, allow_blank=True)
    connector_version = serializers.CharField(max_length=20, allow_blank=True)
    permitted_scope = serializers.CharField(allow_blank=True)
    categories = serializers.ListField(child=serializers.CharField(max_length=80), max_length=50)
    locations = serializers.ListField(child=serializers.CharField(max_length=80), max_length=50)
    languages = serializers.ListField(child=serializers.CharField(max_length=20), max_length=20)
    max_jobs_per_run = serializers.IntegerField(min_value=1, allow_null=True)
    max_jobs_per_day = serializers.IntegerField(min_value=1, allow_null=True)
    max_jobs_per_week = serializers.IntegerField(min_value=1, allow_null=True)
    schedule_cron = serializers.CharField(max_length=50)
    retry_max = serializers.IntegerField(min_value=0, max_value=10)
    rate_limit_override = serializers.IntegerField(min_value=1, max_value=600, allow_null=True)
    crawl_delay_seconds = serializers.FloatField(min_value=0, max_value=3600, allow_null=True)
    country = serializers.CharField(max_length=80, allow_blank=True)
    region = serializers.CharField(max_length=80, allow_blank=True)
    notes = serializers.CharField(allow_blank=True)
    compliance_note = serializers.CharField(allow_blank=True)
    terms_review_status = serializers.ChoiceField(choices=["not_required", "pending", "approved", "rejected"])
    legal_review_status = serializers.ChoiceField(choices=["not_required", "pending", "approved", "rejected"])

    def validate_url(self, value):
        if urlsplit(value).scheme not in ("http", "https"):
            raise serializers.ValidationError("Use an http or https address.")
        return value

    def validate_schedule_cron(self, value):
        if not croniter.is_valid(value):
            raise serializers.ValidationError("Not a valid cron expression.")
        return value


def _caps_error(merged: dict) -> str:
    day, week, run = merged.get("max_jobs_per_day"), merged.get("max_jobs_per_week"), merged.get("max_jobs_per_run")
    if day and week and week < day:
        return "The weekly cap cannot be below the daily cap."
    if run and day and day < run:
        return "The daily cap cannot be below the per-run cap."
    return ""


def _reason(request) -> str:
    return str(_body(request).get("reason") or "").strip()


def _no_reason():
    return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")


def _get_source(source_uuid):
    from apps.jobs.models import Source

    return Source.objects.filter(uuid=source_uuid).first()


def _unique_slug(name: str) -> str:
    from apps.jobs.models import Source

    base = slugify(name)[:100] or "source"
    slug, n = base, 2
    while Source.objects.filter(slug=slug).exists():
        slug = f"{base}-{n}"
        n += 1
    return slug


class SourceListCreateView(APIView):
    permission_classes = [GATE, rbac.HasAdminPermission("sources.view")]

    def get_permissions(self):
        perms = super().get_permissions()
        if self.request.method == "POST":
            perms = [GATE(), rbac.HasAdminPermission("sources.manage")()]
        return perms

    def get(self, request):
        from django.db.models import Q

        from apps.jobs.models import Source

        qs = Source.objects.all().order_by("name")
        q = (request.query_params.get("q") or "").strip()
        if q:
            qs = qs.filter(Q(name__icontains=q) | Q(url__icontains=q) | Q(slug__icontains=q))
        state = request.query_params.get("status")
        if state == "archived":
            qs = qs.filter(archived_at__isnull=False)
        elif state == "active":
            qs = qs.filter(archived_at__isnull=True, is_active=True)
        elif state == "paused":
            qs = qs.filter(archived_at__isnull=True, is_active=False)
        elif state != "all":
            qs = qs.filter(archived_at__isnull=True)
        if request.query_params.get("kind"):
            qs = qs.filter(source_kind=request.query_params["kind"])
        try:
            page = max(int(request.query_params.get("page", 1)), 1)
        except ValueError:
            page = 1
        total = qs.count()
        rows = qs[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]
        return _ok({"count": total, "page": page, "page_size": PAGE_SIZE, "results": [source_row(s) for s in rows]})

    def post(self, request):
        from apps.jobs.models import Source

        data = {k: v for k, v in _body(request).items() if k in EDITABLE}
        defaults = {"ats_platform": "", "connector_version": "", "permitted_scope": "", "categories": [],
                    "locations": [], "languages": [], "max_jobs_per_run": None, "max_jobs_per_day": None,
                    "max_jobs_per_week": None, "schedule_cron": "0 */6 * * *", "retry_max": 3,
                    "rate_limit_override": None, "crawl_delay_seconds": None, "country": "", "region": "",
                    "notes": "", "compliance_note": "", "terms_review_status": "pending",
                    "legal_review_status": "not_required"}
        ser = SourceInput(data={**defaults, **data})
        if not ser.is_valid():
            return _fail("Check the fields.", "validation_error", status.HTTP_400_BAD_REQUEST)
        if err := _caps_error(ser.validated_data):
            return _fail(err, "caps_invalid", status.HTTP_400_BAD_REQUEST)
        try:
            with transaction.atomic():
                # Created paused: it only goes live through Resume, which runs the compliance guard.
                s = Source.objects.create(slug=_unique_slug(ser.validated_data["name"]), type="scraper",
                                          is_active=False, **ser.validated_data)
                record_strict(request=request, action="sources.create", target=f"source:{s.uuid}",
                              status_code=201, reason=_reason(request),
                              after={"name": s.name, "url": s.url, "source_kind": s.source_kind})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(source_row(s), status.HTTP_201_CREATED)


class SourceDetailView(APIView):
    permission_classes = [GATE, rbac.HasAdminPermission("sources.view")]

    def get_permissions(self):
        perms = super().get_permissions()
        if self.request.method == "PATCH":
            perms = [GATE(), rbac.HasAdminPermission("sources.manage")()]
        return perms

    def get(self, request, source_uuid):
        s = _get_source(source_uuid)
        if s is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        return _ok(source_row(s))

    def patch(self, request, source_uuid):
        s = _get_source(source_uuid)
        if s is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        if s.archived_at:
            return _fail("An archived source cannot be edited. Resume it first.", "archived", status.HTTP_409_CONFLICT)
        incoming = {k: v for k, v in _body(request).items() if k in EDITABLE}
        if not incoming:
            return _fail("Nothing to change.", "empty", status.HTTP_400_BAD_REQUEST)
        current = {f: getattr(s, f) for f in EDITABLE}
        ser = SourceInput(data=incoming, partial=True)
        if not ser.is_valid():
            return _fail("Check the fields.", "validation_error", status.HTTP_400_BAD_REQUEST)
        if err := _caps_error({**current, **ser.validated_data}):
            return _fail(err, "caps_invalid", status.HTTP_400_BAD_REQUEST)
        try:
            with transaction.atomic():
                before = {k: current[k] for k in incoming}
                for k in incoming:
                    setattr(s, k, ser.validated_data[k])
                s.save(update_fields=list(incoming))
                record_strict(request=request, action="sources.edit", target=f"source:{s.uuid}", status_code=200,
                              reason=_reason(request), before=before,
                              after={k: ser.validated_data[k] for k in incoming})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(source_row(s))


class SourceTestView(APIView):
    """Dry run: robots check plus one connector fetch. Nothing is stored except the robots result."""

    permission_classes = [GATE, rbac.HasAdminPermission("sources.manage")]

    def post(self, request, source_uuid):
        from apps.scraper.compliance import check_robots
        from apps.scraper.orchestrator import orchestrator

        s = _get_source(source_uuid)
        if s is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        robots = check_robots(s)
        jobs, error = [], ""
        try:
            jobs = orchestrator.scrape_source_fetch_only(s)
        except Exception as exc:  # noqa: BLE001 - report to the admin, do not 500
            error = str(exc)[:300]
        try:
            record_strict(request=request, action="sources.test", target=f"source:{s.uuid}", status_code=200,
                          after={"robots_allowed": robots, "jobs_found": len(jobs), "error": error})
        except _AuditWriteFailed:
            return _audit_down()
        sample = [{"title": str(j.get("title", ""))[:120], "url": str(j.get("apply_url") or j.get("url") or "")[:300]}
                  for j in jobs[:5]]
        return _ok({"robots_allowed": robots, "jobs_found": len(jobs), "sample": sample, "error": error})


class _Transition(APIView):
    permission_classes = [GATE, rbac.HasAdminPermission("sources.manage")]
    action = ""

    def apply(self, s):  # returns an error Response or None
        raise NotImplementedError

    def post(self, request, source_uuid):
        reason = _reason(request)
        if not reason:
            return _no_reason()
        try:
            with transaction.atomic():
                from apps.jobs.models import Source

                s = Source.objects.select_for_update().filter(uuid=source_uuid).first()
                if s is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                before = {"status": _source_status(s), "lifecycle_state": s.lifecycle_state}
                refusal = self.apply(s)
                if refusal is not None:
                    return refusal
                record_strict(request=request, action=self.action, target=f"source:{s.uuid}", status_code=200,
                              reason=reason[:500], before=before,
                              after={"status": _source_status(s), "lifecycle_state": s.lifecycle_state})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(source_row(s))


class SourcePauseView(_Transition):
    action = "sources.pause"

    def apply(self, s):
        if s.archived_at:
            return _fail("The source is archived.", "archived", status.HTTP_409_CONFLICT)
        s.is_active = False
        s.save(update_fields=["is_active"])


class SourceResumeView(_Transition):
    action = "sources.resume"

    def apply(self, s):
        from apps.scraper.compliance import SourceNotCompliant, assert_can_activate

        try:
            assert_can_activate(s)
        except SourceNotCompliant as exc:
            return _fail(exc.reason, exc.code, status.HTTP_409_CONFLICT)
        s.is_active = True
        s.archived_at = None
        if s.lifecycle_state == "disabled":
            s.lifecycle_state = "active"
        s.save(update_fields=["is_active", "archived_at", "lifecycle_state"])


class SourceArchiveView(_Transition):
    action = "sources.archive"

    def apply(self, s):
        s.is_active = False
        s.archived_at = s.archived_at or timezone.now()
        s.lifecycle_state = "disabled"
        s.save(update_fields=["is_active", "archived_at", "lifecycle_state"])


def _scraping_on() -> bool:
    from apps.core.flags import is_enabled

    return is_enabled("scraping")


def _enqueue(source) -> None:
    from apps.scraper.tasks import scrape_single_source

    scrape_single_source.delay(str(source.id))


class SourceRunNowView(APIView):
    permission_classes = [GATE, rbac.HasAdminPermission("sources.run")]

    def post(self, request, source_uuid):
        from apps.scraper.compliance import SourceNotCompliant, assert_can_activate

        reason = _reason(request)
        if not reason:
            return _no_reason()
        s = _get_source(source_uuid)
        if s is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        if s.archived_at:
            return _fail("The source is archived.", "archived", status.HTTP_409_CONFLICT)
        if not _scraping_on():
            return _fail("Scraping is stopped. Switch `scraping` back on first.", "scraping_stopped",
                         status.HTTP_409_CONFLICT)
        try:
            assert_can_activate(s)
        except SourceNotCompliant as exc:
            return _fail(exc.reason, exc.code, status.HTTP_409_CONFLICT)
        try:
            with transaction.atomic():
                record_strict(request=request, action="sources.run_now", target=f"source:{s.uuid}", status_code=202,
                              reason=reason[:500])
        except _AuditWriteFailed:
            return _audit_down()
        _enqueue(s)
        return _ok({"queued": [str(s.uuid)]}, status.HTTP_202_ACCEPTED)


class BackfillView(APIView):
    """Controlled backfill: an explicit list of sources (or one kind/platform), capped, step-up, audited."""

    permission_classes = [GATE, rbac.HasAdminPermission("sources.backfill"), RequiresStepUp]

    def post(self, request):
        from apps.jobs.models import Source
        from apps.scraper.compliance import SourceNotCompliant, assert_can_activate

        body = _body(request)
        reason = _reason(request)
        if not reason:
            return _no_reason()
        qs = Source.objects.filter(archived_at__isnull=True)
        ids = body.get("source_uuids")
        if ids:
            if not isinstance(ids, list):
                return _fail("source_uuids must be a list.", "validation_error", status.HTTP_400_BAD_REQUEST)
            qs = qs.filter(uuid__in=[str(i) for i in ids][:MAX_BACKFILL])
        else:
            filters = {k: body[k] for k in ("source_kind", "ats_platform", "country") if body.get(k)}
            if not filters:
                return _fail("Name sources or a filter.", "scope_required", status.HTTP_400_BAD_REQUEST)
            qs = qs.filter(**filters)
        if not _scraping_on():
            return _fail("Scraping is stopped.", "scraping_stopped", status.HTTP_409_CONFLICT)
        picked, skipped = [], []
        for s in qs.order_by("name")[:MAX_BACKFILL]:
            try:
                assert_can_activate(s)
                picked.append(s)
            except SourceNotCompliant as exc:
                skipped.append({"uuid": str(s.uuid), "reason": exc.reason})
        if not picked:
            return _fail("No source in scope can run.", "nothing_to_run", status.HTTP_409_CONFLICT)
        try:
            with transaction.atomic():
                record_strict(request=request, action="sources.backfill", target=f"sources:{len(picked)}",
                              status_code=202, reason=reason[:500],
                              after={"queued": [str(s.uuid) for s in picked], "skipped": skipped})
        except _AuditWriteFailed:
            return _audit_down()
        for s in picked:
            _enqueue(s)
        return _ok({"queued": [str(s.uuid) for s in picked], "skipped": skipped, "cap": MAX_BACKFILL},
                   status.HTTP_202_ACCEPTED)


class StopAllView(APIView):
    """Kill switch: turns the global `scraping` switch off (every scrape task reads it) and revokes running work.

    Not behind the control-center flag: stopping must always work."""

    permission_classes = [rbac.HasAdminPermission("sources.stop_all"), RequiresStepUp]

    def post(self, request):
        from apps.core.admin_notifications import raise_notification
        from apps.core.models import FeatureFlag

        reason = _reason(request)
        if not reason:
            return _no_reason()
        try:
            with transaction.atomic():
                flag, _ = FeatureFlag.objects.get_or_create(
                    key="scraping", defaults={"label": "Scraping", "category": "scraping", "is_enabled": True})
                before = {"scraping_enabled": flag.is_enabled}
                flag.is_enabled = False
                flag.save(update_fields=["is_enabled"])
                record_strict(request=request, action="sources.stop_all", target="scraping", status_code=200,
                              reason=reason[:500], before=before, after={"scraping_enabled": False})
        except _AuditWriteFailed:
            return _audit_down()
        revoked = _revoke_running()
        raise_notification(category="scraping", severity="critical", title="All scraping was stopped by an admin",
                           body=reason[:500], dedupe_key="scraping:stop_all", entity_ref="scraping")
        return _ok({"scraping_enabled": False, "revoked_tasks": revoked})


def _revoke_running() -> int:
    """Best effort: ask workers to terminate scraper tasks already running. 0 when no broker answers."""
    try:
        from config.celery import app

        active = app.control.inspect(timeout=1.0).active() or {}
        n = 0
        for tasks in active.values():
            for t in tasks:
                if str(t.get("name", "")).startswith("apps.scraper."):
                    app.control.revoke(t["id"], terminate=True)
                    n += 1
        return n
    except Exception:  # noqa: BLE001 - the switch is already off; workers stop at their next check
        logger.warning("stop_all_revoke_unavailable", exc_info=True)
        return 0

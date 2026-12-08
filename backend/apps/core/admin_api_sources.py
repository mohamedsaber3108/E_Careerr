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
from abc import ABC, abstractmethod
import uuid
from urllib.parse import urlsplit

from croniter import croniter
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify
from rest_framework import serializers, status
from rest_framework.views import APIView

from apps.accounts.mfa import RequiresStepUp
from apps.core import rbac
from apps.core.audit import record, record_strict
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
        from apps.scraper.schedule import is_valid

        if not is_valid(value):
            raise serializers.ValidationError("Use a cron expression or an interval such as 'every 30m' (15 minutes to 30 days).")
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


def _get_source(source_uuid, request=None):
    """The source, or None. With `request`, a source outside the user's resource limit counts as not found."""
    from apps.jobs.models import Source

    s = Source.objects.filter(uuid=source_uuid).first()
    if s is not None and request is not None:
        limit = rbac.resource_limit(request.user, "sources")
        if limit is not None and str(s.uuid) not in limit:
            return None
    return s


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
        s = _get_source(source_uuid, request)
        if s is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        return _ok(source_row(s))

    def patch(self, request, source_uuid):
        s = _get_source(source_uuid, request)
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

        s = _get_source(source_uuid, request)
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


class _Transition(ABC, APIView):
    permission_classes = [GATE, rbac.HasAdminPermission("sources.manage")]
    action = ""

    @abstractmethod
    def apply(self, s):  # returns an error Response or None
        """Change the source in place. Return an error Response to refuse, or None to accept."""

    def post(self, request, source_uuid):
        reason = _reason(request)
        if not reason:
            return _no_reason()
        try:
            with transaction.atomic():
                from apps.jobs.models import Source

                s = Source.objects.select_for_update().filter(uuid=source_uuid).first()
                limit = rbac.resource_limit(request.user, "sources")
                if s is None or (limit is not None and str(s.uuid) not in limit):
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
        s = _get_source(source_uuid, request)
        if s is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        # Spec 01 6.1: sources.run held with the "assigned" scope runs only the sources listed on the assignment.
        if not rbac.can_act_on(request.user, "sources.run", "sources", s.uuid):
            record(request=request, action="sources.run_now", target=f"source:{s.uuid}", result="denied",
                   status_code=403, reason="source_not_assigned")
            return _fail("This source is not assigned to you.", "not_assigned", status.HTTP_403_FORBIDDEN)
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
    """Global stop: turns the `scraping` switch off. No new run starts (the beat dispatcher, the 6-hourly sweep,
    run-now and retries all read it); runs already in progress finish. Body `terminate: true` also asks the
    workers to kill running scraper tasks (emergency only).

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
        from apps.jobs.models import Source

        # Runs queued before the switch flipped stay in the broker; each one re-reads the switch when it starts
        # and does nothing (scrape_single_source). They are counted here so the console can say so.
        queued = Source.objects.filter(last_run_status="queued").count()
        revoked = _revoke_running() if _body(request).get("terminate") is True else 0
        raise_notification(category="scraping", severity="critical", title="All scraping was stopped by an admin",
                           body=reason[:500], dedupe_key="scraping:stop_all", entity_ref="scraping")
        return _ok({"scraping_enabled": False, "revoked_tasks": revoked, "terminated": revoked > 0,
                    "queued_sources": queued, "queued_runs": "skipped_when_they_start"})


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


# ---------------------------------------------------------------------------
# Task 2: schedule, quotas, queue, run history, dead-letter
# ---------------------------------------------------------------------------

def _page(request) -> int:
    try:
        return max(int(request.query_params.get("page", 1)), 1)
    except ValueError:
        return 1


def _next_run(s):
    from apps.scraper.schedule import next_run

    if not s.is_active or s.archived_at:
        return None
    return next_run(s.schedule_cron, s.last_run_at)


class QuotaView(APIView):
    """Quota use for one source (GET) and the global daily cap (GET/PUT)."""

    permission_classes = [GATE, rbac.HasAdminPermission("sources.view")]

    def get_permissions(self):
        perms = super().get_permissions()
        if self.request.method == "PUT":
            perms = [GATE(), rbac.HasAdminPermission("sources.manage")()]
        return perms

    def get(self, request):
        from apps.scraper import ops

        out = {"global_max_jobs_per_day": ops.global_daily_cap(), "global_used_today": None}
        if out["global_max_jobs_per_day"]:
            out["global_used_today"] = ops.global_used_today()
        sid = request.query_params.get("source")
        if sid:
            s = _get_source(sid)
            if s is None:
                return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
            out["source"] = ops.quota_status(s) | {"next_run_at": _next_run(s)}
        return _ok(out)

    def put(self, request):
        from apps.core.models import FeatureFlag
        from apps.scraper.ops import GLOBAL_CAP_KEY

        reason = _reason(request)
        value = _body(request).get("global_max_jobs_per_day")
        if value is not None and (not isinstance(value, int) or isinstance(value, bool) or value < 1):
            return _fail("Use a whole number of 1 or more, or null to remove the cap.", "validation_error",
                         status.HTTP_400_BAD_REQUEST, "global_max_jobs_per_day")
        if not reason:
            return _no_reason()
        try:
            with transaction.atomic():
                flag, _ = FeatureFlag.objects.get_or_create(
                    key="scraping", defaults={"label": "Scraping", "category": "scraping", "is_enabled": True})
                meta = dict(flag.metadata or {})
                before = {GLOBAL_CAP_KEY: meta.get(GLOBAL_CAP_KEY)}
                if value is None:
                    meta.pop(GLOBAL_CAP_KEY, None)
                else:
                    meta[GLOBAL_CAP_KEY] = value
                flag.metadata = meta
                flag.save(update_fields=["metadata"])
                record_strict(request=request, action="sources.global_quota", target="scraping", status_code=200,
                              reason=reason[:500], before=before, after={GLOBAL_CAP_KEY: value})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({GLOBAL_CAP_KEY: value})


class QueueView(APIView):
    permission_classes = [GATE, rbac.HasAdminPermission("sources.view")]

    def get(self, request):
        from apps.jobs.models import Source
        from apps.scraper.models import ScraperDeadLetter

        workers = _workers()
        running = Source.objects.filter(last_run_status="running", archived_at__isnull=True)
        retrying = Source.objects.filter(is_active=True, archived_at__isnull=True, error_count__gt=0)
        brief = lambda qs: [{"uuid": str(s.uuid), "name": s.name, "error_count": s.error_count,  # noqa: E731
                             "last_run_at": s.last_run_at} for s in qs[:50]]
        return _ok({
            "scraping_enabled": _scraping_on(),
            "workers": workers,
            "running": brief(running),
            "retrying": brief(retrying),
            "counts": {
                "running": running.count(), "retrying": retrying.count(),
                "dead_letter": ScraperDeadLetter.objects.filter(status="pending").count(),
                "active_sources": Source.objects.filter(is_active=True, archived_at__isnull=True).count(),
                "paused_sources": Source.objects.filter(is_active=False, archived_at__isnull=True).count(),
            },
        })


def _workers() -> dict:
    """Celery view of the queue. `available` is False when no worker answers (shown as such, never faked)."""
    try:
        from config.celery import app

        insp = app.control.inspect(timeout=1.0)
        active, reserved = insp.active() or {}, insp.reserved() or {}
        if not active and not reserved:
            return {"available": False, "names": [], "active": 0, "queued": 0}
        mine = lambda d: sum(1 for ts in d.values() for t in ts if str(t.get("name", "")).startswith("apps.scraper."))  # noqa: E731
        return {"available": True, "names": sorted(set(active) | set(reserved)), "active": mine(active),
                "queued": mine(reserved)}
    except Exception:  # noqa: BLE001
        logger.warning("queue_inspect_unavailable", exc_info=True)
        return {"available": False, "names": [], "active": 0, "queued": 0}


class RunHistoryView(APIView):
    permission_classes = [GATE, rbac.HasAdminPermission("sources.view")]

    def get(self, request):
        from apps.scraper.models import ScraperRun

        qs = ScraperRun.objects.select_related("source").order_by("-started_at")
        if request.query_params.get("source"):
            qs = qs.filter(source__uuid=request.query_params["source"])
        if request.query_params.get("failed") == "1":
            qs = qs.filter(errors__gt=0)
        page = _page(request)
        rows = qs[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]
        return _ok({"count": qs.count(), "page": page, "page_size": PAGE_SIZE, "results": [{
            "uuid": str(r.uuid), "source": r.source.name, "source_uuid": str(r.source.uuid),
            "started_at": r.started_at, "finished_at": r.finished_at, "strategy_tier": r.strategy_tier,
            "fetched": r.fetched, "created": r.created, "updated": r.updated, "duplicates": r.duplicates,
            "errors": r.errors, "degraded": r.degraded, "zero_yield_anomaly": r.zero_yield_anomaly,
            "direct_apply_resolution_rate": r.direct_apply_resolution_rate,
        } for r in rows]})


def _dl_row(d) -> dict:
    return {"uuid": str(d.uuid), "source": d.source.name, "source_uuid": str(d.source.uuid), "error": d.error[:500],
            "attempts": d.attempts, "status": d.status, "created_at": d.created_at, "resolved_at": d.resolved_at,
            "resolved_note": d.resolved_note}


class DeadLetterListView(APIView):
    permission_classes = [GATE, rbac.HasAdminPermission("sources.view")]

    def get(self, request):
        from apps.scraper.models import ScraperDeadLetter

        qs = ScraperDeadLetter.objects.select_related("source").order_by("-created_at")
        st = request.query_params.get("status", "pending")
        if st != "all":
            qs = qs.filter(status=st)
        page = _page(request)
        rows = qs[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]
        return _ok({"count": qs.count(), "page": page, "page_size": PAGE_SIZE, "results": [_dl_row(d) for d in rows]})


class _DeadLetterAction(APIView):
    permission_classes = [GATE, rbac.HasAdminPermission("sources.run")]
    action = ""
    new_status = ""

    def post(self, request, dl_uuid):
        from apps.scraper.models import ScraperDeadLetter

        reason = _reason(request)
        if not reason:
            return _no_reason()
        try:
            with transaction.atomic():
                d = ScraperDeadLetter.objects.select_for_update().select_related("source").filter(uuid=dl_uuid).first()
                if d is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                if d.status != "pending":
                    return _fail("Already handled.", "already_handled", status.HTTP_409_CONFLICT)
                if self.new_status == "retried" and (d.source.archived_at or not _scraping_on()):
                    return _fail("The source is archived or scraping is stopped.", "cannot_retry",
                                 status.HTTP_409_CONFLICT)
                d.status, d.resolved_at, d.resolved_note = self.new_status, timezone.now(), reason[:300]
                d.save(update_fields=["status", "resolved_at", "resolved_note", "updated_at"])
                record_strict(request=request, action=self.action, target=f"dead_letter:{d.uuid}",
                              status_code=200, reason=reason[:500], after={"source": str(d.source.uuid)})
        except _AuditWriteFailed:
            return _audit_down()
        if self.new_status == "retried":
            _enqueue(d.source)
        return _ok(_dl_row(d))


class DeadLetterRetryView(_DeadLetterAction):
    action, new_status = "sources.dead_letter_retry", "retried"


class DeadLetterDismissView(_DeadLetterAction):
    action, new_status = "sources.dead_letter_dismiss", "dismissed"


# ---------------------------------------------------------------------------
# Task 10: scraping analytics
# ---------------------------------------------------------------------------

def _top(qs, field: str, n: int = 10) -> list[dict]:
    from django.db.models import Count

    return [{"name": r[field] or "", "count": r["c"]}
            for r in qs.exclude(**{f"{field}__isnull": True}).values(field).annotate(c=Count("id")).order_by("-c")[:n]]


class AnalyticsView(APIView):
    """Scraping analytics for the last `days` days (1-90, default 7). Counts only; no personal data."""

    permission_classes = [GATE, rbac.HasAdminPermission("sources.view")]

    def get(self, request):
        from datetime import timedelta

        from django.db.models import Avg, Count, Q, Sum
        from django.db.models.functions import TruncDate

        from apps.jobs.models import Job, JobTag
        from apps.scraper.models import ScraperRun
        from apps.users.models import RecommendationFeedback

        try:
            days = min(max(int(request.query_params.get("days", 7)), 1), 90)
        except ValueError:
            days = 7
        since = timezone.now() - timedelta(days=days)
        runs = ScraperRun.objects.filter(started_at__gte=since)
        tot = runs.aggregate(runs=Count("id"), failed=Count("id", filter=Q(errors__gt=0)), new=Sum("created"),
                             updated=Sum("updated"), duplicates=Sum("duplicates"), fetched=Sum("fetched"),
                             cand=Sum("direct_apply_candidates"), ver=Sum("direct_apply_verified"))
        per_day = (runs.annotate(day=TruncDate("started_at")).values("day", "source__name")
                   .annotate(jobs=Sum("created")).order_by("day", "source__name"))
        jobs = Job.objects.filter(scraped_at__gte=since)
        live = Job.objects.filter(is_expired=False, status="active")
        n_live = live.count()
        complete = live.exclude(description="").exclude(location="").exclude(direct_apply_url="")
        feedback = RecommendationFeedback.objects.filter(created_at__gte=since)
        ages = [(timezone.now().date() - d).days for d in live.values_list("posted_at", flat=True)[:5000]]
        funnel = {s: feedback.filter(signal=s).count() for s in ("impression", "view", "apply")}
        return _ok({
            "days": days,
            "runs": {"total": tot["runs"] or 0, "failed": tot["failed"] or 0,
                     "succeeded": (tot["runs"] or 0) - (tot["failed"] or 0)},
            "jobs": {"fetched": tot["fetched"] or 0, "new": tot["new"] or 0, "updated": tot["updated"] or 0,
                     "duplicates": tot["duplicates"] or 0,
                     "expired": Job.objects.filter(is_expired=True, updated_at__gte=since).count()},
            "direct_link_validity": round((tot["ver"] or 0) / tot["cand"], 4) if tot["cand"] else None,
            "freshness_days_avg": round(sum(ages) / len(ages), 1) if ages else None,
            "completeness": round(complete.count() / n_live, 4) if n_live else None,
            "per_source_per_day": [{"day": r["day"].isoformat(), "source": r["source__name"], "jobs": r["jobs"] or 0}
                                   for r in per_day[:500]],
            "top_sources": _top(jobs, "source__name"),
            "top_companies": _top(jobs, "company__name"),
            "top_categories": _top(jobs, "industry"),
            "top_locations": _top(jobs, "location"),
            "top_skills": [{"name": r["tag__name"], "count": r["c"]} for r in
                           JobTag.objects.filter(job__in=jobs, tag__category="skill").values("tag__name")
                           .annotate(c=Count("id")).order_by("-c")[:10]],
            "salary": jobs.filter(salary_min__isnull=False).aggregate(
                min_avg=Avg("salary_min"), max_avg=Avg("salary_max"), with_salary=Count("id")),
            "funnel": funnel,
        })


# ---------------------------------------------------------------------------
# Task 9: company identity review queue (aliases, conflicts)
# ---------------------------------------------------------------------------

def _co(c) -> dict:
    return {"uuid": str(c.uuid), "name": c.name, "slug": c.slug, "domain": c.domain}


def _conflict_row(c) -> dict:
    return {"uuid": str(c.uuid), "company": _co(c.company), "other_company": _co(c.other_company),
            "platform": c.platform, "tenant_slug": c.tenant_slug, "reason": c.reason, "evidence": c.evidence,
            "status": c.status, "created_at": c.created_at, "resolved_at": c.resolved_at,
            "resolved_note": c.resolved_note}


class IdentityConflictListView(APIView):
    permission_classes = [GATE, rbac.HasAdminPermission("sources.view")]

    def get(self, request):
        from apps.jobs.models import CompanyIdentityConflict

        qs = CompanyIdentityConflict.objects.select_related("company", "other_company").order_by("-created_at")
        st = request.query_params.get("status", "open")
        if st != "all":
            qs = qs.filter(status=st)
        page = _page(request)
        rows = qs[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]
        return _ok({"count": qs.count(), "page": page, "page_size": PAGE_SIZE,
                    "results": [_conflict_row(c) for c in rows]})


class IdentityConflictResolveView(APIView):
    """link: the rival Company's name and domain become aliases of the kept one, and its stored jobs and ATS
    tenant identities move to the kept Company (one transaction; the moved ids are kept in the conflict and in
    the audit row). unlink (on a linked conflict): moves them back, removes the aliases that link created and
    reopens the conflict. reassign: the tenant is re-pointed at the rival Company. dismiss: no change.
    No Company row is deleted."""

    permission_classes = [GATE, rbac.HasAdminPermission("sources.manage")]

    def post(self, request, conflict_uuid):
        from apps.jobs.company_resolution import normalize_domain, normalize_name_key
        from apps.jobs.models import CompanyAlias, CompanyIdentityConflict, CompanyResolutionIdentity, Job

        reason = _reason(request)
        if not reason:
            return _no_reason()
        action = str(_body(request).get("action") or "")
        if action not in ("link", "reassign", "dismiss", "unlink"):
            return _fail("Choose link, unlink, reassign or dismiss.", "bad_action", status.HTTP_400_BAD_REQUEST,
                         "action")
        audit_after = None
        try:
            with transaction.atomic():
                c = (CompanyIdentityConflict.objects.select_for_update().select_related("company", "other_company")
                     .filter(uuid=conflict_uuid).first())
                if c is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                if c.status != ("linked" if action == "unlink" else "open"):
                    return _fail("Already handled." if action != "unlink" else "Only a linked conflict can be undone.",
                                 "already_handled", status.HTTP_409_CONFLICT)
                if action == "link":
                    alias_ids = []
                    key = normalize_name_key(c.other_company.name)
                    dom = normalize_domain(c.other_company.domain)
                    for kind, value in (("name", key), ("domain", dom if dom != normalize_domain(c.company.domain) else "")):
                        if value:
                            a, made = CompanyAlias.objects.get_or_create(kind=kind, value=value,
                                                                         defaults={"company": c.company})
                            if made:
                                alias_ids.append(a.pk)
                    job_ids = list(Job.objects.filter(company=c.other_company).values_list("pk", flat=True))
                    Job.objects.filter(pk__in=job_ids).update(company=c.company)
                    ident_ids = list(CompanyResolutionIdentity.objects.filter(company=c.other_company)
                                     .values_list("pk", flat=True))
                    CompanyResolutionIdentity.objects.filter(pk__in=ident_ids).update(company=c.company)
                    audit_after = {"previous_company": str(c.other_company.uuid), "job_ids": job_ids,
                                   "identity_ids": ident_ids, "alias_ids": alias_ids}
                    c.evidence = {**(c.evidence or {}), "link": audit_after}
                    c.status = "linked"
                elif action == "unlink":
                    link = (c.evidence or {}).get("link") or {}
                    Job.objects.filter(pk__in=link.get("job_ids", []), company=c.company) \
                        .update(company=c.other_company)
                    CompanyResolutionIdentity.objects.filter(pk__in=link.get("identity_ids", []), company=c.company) \
                        .update(company=c.other_company)
                    CompanyAlias.objects.filter(pk__in=link.get("alias_ids", []), company=c.company).delete()
                    audit_after = {"restored_company": str(c.other_company.uuid), **link}
                    c.evidence = {k: v for k, v in (c.evidence or {}).items() if k != "link"}
                    c.status = "open"
                elif action == "reassign":
                    if not (c.platform and c.tenant_slug):
                        return _fail("This conflict has no tenant to reassign.", "no_tenant",
                                     status.HTTP_400_BAD_REQUEST)
                    CompanyResolutionIdentity.objects.filter(platform=c.platform, tenant_slug=c.tenant_slug) \
                        .update(company=c.other_company, matched_by="admin")
                    c.status = "reassigned"
                else:
                    c.status = "dismissed"
                c.resolved_at = None if action == "unlink" else timezone.now()
                c.resolved_note = "" if action == "unlink" else reason[:300]
                c.save(update_fields=["status", "evidence", "resolved_at", "resolved_note", "updated_at"])
                record_strict(request=request, action=f"sources.identity_{action}", target=f"identity_conflict:{c.uuid}",
                              status_code=200, reason=reason[:500],
                              after={"company": str(c.company.uuid), "other": str(c.other_company.uuid),
                                     **(audit_after or {})})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_conflict_row(c))


class CompanyAliasView(APIView):
    """GET ?company=<uuid> lists aliases; POST {company, kind, value, reason} adds one."""

    permission_classes = [GATE, rbac.HasAdminPermission("sources.view")]

    def get_permissions(self):
        if self.request.method == "POST":
            return [GATE(), rbac.HasAdminPermission("sources.manage")()]
        return super().get_permissions()

    @staticmethod
    def _row(a) -> dict:
        return {"uuid": str(a.uuid), "kind": a.kind, "value": a.value, "company": _co(a.company), "note": a.note}

    def get(self, request):
        from apps.jobs.models import CompanyAlias

        qs = CompanyAlias.objects.select_related("company").order_by("-created_at")
        if request.query_params.get("company"):
            qs = qs.filter(company__uuid=request.query_params["company"])
        return _ok({"results": [self._row(a) for a in qs[:200]]})

    def post(self, request):
        from apps.jobs.company_resolution import normalize_domain, normalize_name_key
        from apps.jobs.models import Company, CompanyAlias

        reason = _reason(request)
        if not reason:
            return _no_reason()
        body = _body(request)
        kind = str(body.get("kind") or "")
        raw = str(body.get("value") or "")
        value = normalize_domain(raw) if kind == "domain" else normalize_name_key(raw) if kind == "name" else ""
        company = Company.objects.filter(uuid=str(body.get("company") or "")).first() if body.get("company") else None
        if not value or company is None:
            return _fail("Choose a company, a kind (name or domain) and a value.", "validation_error",
                         status.HTTP_400_BAD_REQUEST)
        if CompanyAlias.objects.filter(kind=kind, value=value).exists():
            return _fail("This alias already exists.", "duplicate", status.HTTP_409_CONFLICT, "value")
        try:
            with transaction.atomic():
                a = CompanyAlias.objects.create(company=company, kind=kind, value=value, note=reason[:300])
                record_strict(request=request, action="sources.alias_add", target=f"company_alias:{a.uuid}",
                              status_code=201, reason=reason[:500], after={"kind": kind, "value": value})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(self._row(a), status.HTTP_201_CREATED)


# ---------------------------------------------------------------------------
# Task 10: per-source health cards (freshness, yield, verified-link rate)
# ---------------------------------------------------------------------------

class SourceHealthView(APIView):
    """One row per non-archived source for the last `days` days (1-90, default 7)."""

    permission_classes = [GATE, rbac.HasAdminPermission("sources.view")]

    def get(self, request):
        from datetime import timedelta

        from django.db.models import Count, Q, Sum

        from apps.jobs.models import Source
        from apps.scraper.models import ScraperRun

        try:
            days = min(max(int(request.query_params.get("days", 7)), 1), 90)
        except ValueError:
            days = 7
        now = timezone.now()
        agg = {r["source_id"]: r for r in ScraperRun.objects.filter(started_at__gte=now - timedelta(days=days))
               .values("source_id").annotate(runs=Count("id"), failed=Count("id", filter=Q(errors__gt=0)),
                                             fetched=Sum("fetched"), created=Sum("created"),
                                             cand=Sum("direct_apply_candidates"), ver=Sum("direct_apply_verified"))}
        out = []
        for s in Source.objects.filter(archived_at__isnull=True).order_by("name")[:500]:
            a = agg.get(s.pk, {})
            runs, cand = a.get("runs") or 0, a.get("cand") or 0
            out.append({
                "uuid": str(s.uuid), "name": s.name, "status": _source_status(s),
                "freshness_hours": round((now - s.last_success_at).total_seconds() / 3600, 1)
                if s.last_success_at else None,
                "runs": runs, "failed_runs": a.get("failed") or 0,
                "fetched": a.get("fetched") or 0, "new_jobs": a.get("created") or 0,
                "yield_per_run": round((a.get("created") or 0) / runs, 1) if runs else None,
                "verified_link_rate": round((a.get("ver") or 0) / cand, 4) if cand else None,
            })
        return _ok({"days": days, "results": out})


# ---------------------------------------------------------------------------
# Job quality: pending-review list (employer-link candidates held at low confidence)
# ---------------------------------------------------------------------------

QUALITY = FeatureEnabled("job_quality_sweep", default=False)


def _pending_row(j) -> dict:
    cand = (j.field_provenance or {}).get("employer_resolution") or {}
    return {"uuid": str(j.uuid), "title": j.title, "company": j.company.name, "location": j.location,
            "source_url": j.source_url, "candidate_url": cand.get("url", ""),
            "confidence": cand.get("confidence"), "method": cand.get("method", ""),
            "evidence": cand.get("evidence", {}), "held_at": j.updated_at}


class PendingReviewListView(APIView):
    permission_classes = [GATE, QUALITY, rbac.HasAdminPermission("sources.view")]

    def get(self, request):
        from apps.jobs.models import Job

        qs = Job.objects.filter(quality_state="pending_review").select_related("company").order_by("-updated_at")
        page = _page(request)
        rows = qs[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]
        return _ok({"count": qs.count(), "page": page, "page_size": PAGE_SIZE,
                    "results": [_pending_row(j) for j in rows]})


class PendingReviewDecideView(APIView):
    """accept: the candidate link becomes the job's direct apply URL, still unverified (the verification
    engine decides later) and the job returns to needs_verification. reject: the candidate is dropped and
    the job returns to needs_verification without a link. Both need a reason and write an audit row."""

    permission_classes = [GATE, QUALITY, rbac.HasAdminPermission("sources.manage")]

    def post(self, request, job_uuid):
        from apps.jobs.models import Job
        from apps.scraper.pipeline.employer_resolver import HELD_FLAG, is_aggregator_url

        reason = _reason(request)
        if not reason:
            return _no_reason()
        action = str(_body(request).get("action") or "")
        if action not in ("accept", "reject"):
            return _fail("Choose accept or reject.", "bad_action", status.HTTP_400_BAD_REQUEST, "action")
        try:
            with transaction.atomic():
                j = Job.objects.select_for_update().select_related("company").filter(uuid=job_uuid).first()
                if j is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                if j.quality_state != "pending_review":
                    return _fail("Already handled.", "already_handled", status.HTTP_409_CONFLICT)
                prov = dict(j.field_provenance or {})
                cand = dict(prov.get("employer_resolution") or {})
                fields = ["quality_state", "legitimacy_flags", "field_provenance", "updated_at"]
                if action == "accept":
                    url = cand.get("url", "")
                    if not url or is_aggregator_url(url):
                        return _fail("There is no valid candidate link.", "no_candidate", status.HTTP_400_BAD_REQUEST)
                    j.direct_apply_url, j.apply_url_verified = url, False
                    fields += ["direct_apply_url", "apply_url_verified"]
                cand["decision"] = {"action": action, "at": timezone.now().isoformat(), "reason": reason[:300]}
                prov["employer_resolution"] = cand
                j.field_provenance = prov
                j.legitimacy_flags = [f for f in (j.legitimacy_flags or []) if f != HELD_FLAG]
                j.quality_state = "needs_verification"
                j.save(update_fields=fields)
                record_strict(request=request, action=f"sources.pending_review_{action}", target=f"job:{j.uuid}",
                              status_code=200, reason=reason[:500], after={"candidate": cand.get("url", "")})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"uuid": str(j.uuid), "quality_state": j.quality_state, "decision": action})


# ---------------------------------------------------------------------------
# "Add source from a careers URL" wizard: propose (no writes), then create paused
# ---------------------------------------------------------------------------

class SourceProposeView(APIView):
    """POST {url}: one robots-checked fetch, ATS and JSON-LD detection, and a preview of the first jobs.
    Writes nothing."""

    permission_classes = [GATE, rbac.HasAdminPermission("sources.manage")]

    def post(self, request):
        from apps.scraper.source_proposal import ProposalError, propose

        try:
            data = propose(str(_body(request).get("url") or ""))
        except ProposalError as exc:
            return _fail(exc.message, exc.code, status.HTTP_400_BAD_REQUEST, "url")
        return _ok(data)


class SourceFromUrlView(APIView):
    """POST {url, name, platform, slug, compliance_note, reason}: creates the Source PAUSED. The board URL is
    rebuilt on the server from platform and slug; the compliance note is required here and the robots check is
    run and stored so Resume can pass the activation guard."""

    permission_classes = [GATE, rbac.HasAdminPermission("sources.manage")]

    def post(self, request):
        import re

        from apps.jobs.models import Source
        from apps.scraper import compliance
        from apps.scraper.source_proposal import SLUG_RULES, _host
        from apps.verification.models import is_blocked_domain

        body = _body(request)
        reason = _reason(request)
        if not reason:
            return _no_reason()
        url = str(body.get("url") or "").strip()
        note = str(body.get("compliance_note") or "").strip()
        platform, slug = str(body.get("platform") or "").strip(), str(body.get("slug") or "").strip()
        if not note:
            return _fail("A compliance note is required.", "compliance_note_required", status.HTTP_400_BAD_REQUEST,
                         "compliance_note")
        if urlsplit(url).scheme not in ("http", "https") or is_blocked_domain(_host(url)):
            return _fail("Use an employer address, not a job aggregator.", "aggregator_host",
                         status.HTTP_400_BAD_REQUEST, "url")
        kind, source_url = "careers_page", url
        if platform:
            rule = SLUG_RULES.get(platform)
            if rule is None or not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", slug):
                return _fail("Unknown platform or slug.", "bad_platform", status.HTTP_400_BAD_REQUEST, "platform")
            kind, source_url = "ats_board", rule[1].format(slug=slug)
        ser = SourceInput(data={
            "name": str(body.get("name") or _host(url))[:100], "url": source_url, "source_kind": kind,
            "ats_platform": platform, "connector_version": "", "permitted_scope": "", "categories": [],
            "locations": [], "languages": [], "max_jobs_per_run": None, "max_jobs_per_day": None,
            "max_jobs_per_week": None, "schedule_cron": "0 */6 * * *", "retry_max": 3, "rate_limit_override": None,
            "crawl_delay_seconds": None, "country": "", "region": "", "notes": f"Added from {url}"[:300],
            "compliance_note": note, "terms_review_status": "pending", "legal_review_status": "not_required"})
        if not ser.is_valid():
            return _fail("Check the fields.", "validation_error", status.HTTP_400_BAD_REQUEST)
        if Source.objects.filter(url=source_url, archived_at__isnull=True).exists():
            return _fail("This source already exists.", "duplicate", status.HTTP_409_CONFLICT, "url")
        # Connectors read the tenant from Source.slug minus "-<platform>", so a board source must carry the
        # validated platform slug, not a name-derived one.
        if platform:
            source_slug = f"{slug}-{platform}"
            if Source.objects.filter(slug=source_slug).exists():
                return _fail("This source already exists.", "duplicate", status.HTTP_409_CONFLICT, "slug")
        else:
            source_slug = _unique_slug(ser.validated_data["name"])
        from apps.scraper.models import SourceProposal

        proposal = None
        if body.get("proposal"):
            try:
                proposal_uuid = uuid.UUID(str(body["proposal"]))
            except ValueError:
                return _fail("Not a valid proposal id.", "bad_proposal", status.HTTP_400_BAD_REQUEST, "proposal")
            proposal = SourceProposal.objects.filter(uuid=proposal_uuid).first()
        if proposal is not None and proposal.status != "open":
            return _fail("This proposal was already handled.", "already_handled", status.HTTP_409_CONFLICT)
        # The robots.txt request is a network call: it runs before the transaction, never inside it.
        class _Probe:  # check_robots only needs .url and writable robots fields
            url = source_url

        robots_allowed = compliance.check_robots(_Probe(), save=False)
        try:
            with transaction.atomic():
                s = Source.objects.create(slug=source_slug, type="scraper", is_active=False,
                                          robots_allowed=robots_allowed, robots_checked_at=timezone.now(),
                                          **ser.validated_data)
                record_strict(request=request, action="sources.create_from_url", target=f"source:{s.uuid}",
                              status_code=201, reason=reason[:500],
                              after={"name": s.name, "url": s.url, "ats_platform": platform, "from": url})
                if proposal is not None:
                    proposal.status, proposal.source = "accepted", s
                    proposal.decided_at, proposal.decision_note = timezone.now(), reason[:300]
                    proposal.save(update_fields=["status", "source", "decided_at", "decision_note", "updated_at"])
                    record_strict(request=request, action="sources.proposal_accept",
                                  target=f"source_proposal:{proposal.uuid}", status_code=201, reason=reason[:500],
                                  after={"source": str(s.uuid), "origin": proposal.origin})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(source_row(s), status.HTTP_201_CREATED)


# ---------------------------------------------------------------------------
# Coverage by country and region group (cached 10 minutes, counts only)
# ---------------------------------------------------------------------------

class CoverageView(APIView):
    permission_classes = [GATE, rbac.HasAdminPermission("sources.view")]

    def get(self, request):
        from apps.scraper.coverage import get_coverage

        return _ok(get_coverage(refresh=request.query_params.get("refresh") == "1"))


# ---------------------------------------------------------------------------
# Company merge: candidates (read) and merge (audited; the old row is kept with merged_into set)
# ---------------------------------------------------------------------------

class MergeCandidatesView(APIView):
    permission_classes = [GATE, rbac.HasAdminPermission("sources.view")]

    def get(self, request):
        from apps.jobs.company_merge import find_candidates

        rows = find_candidates()[:100]
        return _ok({"results": [{"keep": _co(r["keep"]), "duplicate": _co(r["duplicate"]), "reasons": r["reasons"],
                                 "keep_jobs": r["keep_jobs"], "duplicate_jobs": r["duplicate_jobs"]} for r in rows]})


class CompanyMergeView(APIView):
    """POST {duplicate, keep, reason}: moves the duplicate's jobs, tenants and aliases to `keep` and sets
    `merged_into` on the duplicate. Nothing is deleted. Audit action: sources.company_merge."""

    permission_classes = [GATE, rbac.HasAdminPermission("sources.manage")]

    def post(self, request):
        from apps.jobs.company_merge import MergeRefused, merge
        from apps.jobs.models import Company

        reason = _reason(request)
        if not reason:
            return _no_reason()
        body = _body(request)
        dupe = Company.objects.filter(uuid=str(body.get("duplicate") or "")).first() if body.get("duplicate") else None
        keep = Company.objects.filter(uuid=str(body.get("keep") or "")).first() if body.get("keep") else None
        if dupe is None or keep is None:
            return _fail("Choose two companies.", "not_found", status.HTTP_404_NOT_FOUND)
        try:
            with transaction.atomic():
                moved = merge(dupe, keep)
                record_strict(request=request, action="sources.company_merge", target=f"company:{moved['duplicate']}",
                              status_code=200, reason=reason[:500], after=moved)
        except MergeRefused as exc:
            return _fail(exc.message, exc.code, status.HTTP_409_CONFLICT)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"kept": _co(keep), "merged": _co(dupe), "jobs_moved": len(moved["job_ids"])})


# ---------------------------------------------------------------------------
# Job quality: counts per state and the last sweep (read-only; shown even while the switch is off)
# ---------------------------------------------------------------------------

QUALITY_STATES = ("active", "probably_active", "direct_verified", "needs_verification", "pending_review", "stale",
                  "expired", "archived", "broken", "duplicate", "rejected", "broken_link")


class QualityStatusView(APIView):
    permission_classes = [GATE, rbac.HasAdminPermission("sources.view")]

    def get(self, request):
        from django.conf import settings
        from django.db.models import Count

        from apps.core.flags import is_enabled
        from apps.core.models import PipelineHealth
        from apps.jobs.models import Job

        raw = {r["quality_state"]: r["n"] for r in Job.objects.order_by().values("quality_state").annotate(n=Count("id"))}
        counts = [{"state": s, "count": raw.pop(s, 0), "visible": s in Job.QUALITY_VISIBLE_STATES} for s in QUALITY_STATES]
        counts += [{"state": s, "count": n, "visible": s in Job.QUALITY_VISIBLE_STATES} for s, n in sorted(raw.items())]
        last = PipelineHealth.objects.filter(task_name="job_quality_sweep").first()
        return _ok({
            "counts": counts,
            "total": sum(c["count"] for c in counts),
            "switch_on": is_enabled("job_quality_sweep", default=False),
            "reverify_on": bool(getattr(settings, "VERIFICATION_REVERIFY_ENABLED", False)),
            "last_sweep": None if last is None else {
                "at": last.last_run_at, "status": last.last_status, "seconds": last.last_duration,
                "runs": last.run_count, "error": (last.last_error or "")[:200]},
        })


# ---------------------------------------------------------------------------
# Source proposals: discovered employers waiting for staff review (never active, never auto-created)
# ---------------------------------------------------------------------------

def _proposal_row(p) -> dict:
    return {"uuid": str(p.uuid), "name": p.name, "domain": p.domain, "careers_url": p.careers_url,
            "platform": p.platform, "slug": p.slug, "board_url": p.board_url, "origin": p.origin, "region": p.region,
            "country": p.country, "evidence": p.evidence, "seen_count": p.seen_count, "status": p.status,
            "created_at": p.created_at, "decision_note": p.decision_note}


class ProposalListView(APIView):
    """GET ?status=open|accepted|dismissed|all (default open), ?region=egypt|gulf|other, ?origin=, ?page="""

    permission_classes = [GATE, rbac.HasAdminPermission("sources.view")]

    def get(self, request):
        from apps.scraper.models import SourceProposal

        qs = SourceProposal.objects.order_by("-created_at")
        st = request.query_params.get("status", "open")
        if st != "all":
            qs = qs.filter(status=st)
        for field in ("region", "origin"):
            if request.query_params.get(field):
                qs = qs.filter(**{field: request.query_params[field]})
        page = _page(request)
        rows = qs[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]
        return _ok({"count": qs.count(), "page": page, "page_size": PAGE_SIZE,
                    "results": [_proposal_row(p) for p in rows]})


class ProposalDismissView(APIView):
    permission_classes = [GATE, rbac.HasAdminPermission("sources.manage")]

    def post(self, request, proposal_uuid):
        from apps.scraper.models import SourceProposal

        reason = _reason(request)
        if not reason:
            return _no_reason()
        try:
            with transaction.atomic():
                p = SourceProposal.objects.select_for_update().filter(uuid=proposal_uuid).first()
                if p is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                if p.status != "open":
                    return _fail("Already handled.", "already_handled", status.HTTP_409_CONFLICT)
                p.status, p.decided_at, p.decision_note = "dismissed", timezone.now(), reason[:300]
                p.save(update_fields=["status", "decided_at", "decision_note", "updated_at"])
                record_strict(request=request, action="sources.proposal_dismiss",
                              target=f"source_proposal:{p.uuid}", status_code=200, reason=reason[:500],
                              after={"origin": p.origin, "dedupe_key": p.dedupe_key})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_proposal_row(p))

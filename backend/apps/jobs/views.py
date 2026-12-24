import logging
import uuid
from apps.core.filters import SafeOrderingFilter
from django.db import IntegrityError, transaction
from rest_framework.exceptions import APIException
from rest_framework import generics, status, filters
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, IsAuthenticatedOrReadOnly, AllowAny
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema, OpenApiParameter, OpenApiTypes
from apps.jobs.models import Company, Source, Tag, Job
from apps.jobs.serializers import (
    CompanySerializer, CompanyWriteSerializer,
    SourceSerializer, PublicSourceSerializer, TagSerializer,
    JobListSerializer, JobDetailSerializer, JobWriteSerializer,
)
from apps.jobs.filters import JobFilter, country_first
from apps.payments.entitlements import RequiresFeatureFor
from rest_framework.throttling import UserRateThrottle
from django.core.exceptions import ValidationError
from apps.jobs.visibility import public_visible_jobs
from apps.core.permissions import IsAdminRole
from apps.core.flags import FeatureEnabled, is_enabled
from apps.jobs import company_insight
from rest_framework.decorators import permission_classes
from apps.core.pagination import StandardPagination
from apps.events.emitter import emit
from apps.events.types import (
    JOB_VIEWED, JOB_SAVED, JOB_UNSAVED, JOB_APPLIED, JOB_DISMISSED,
    SEARCH_PERFORMED, SEARCH_RESULT_CLICKED,
    USER_REGISTERED, USER_LOGGED_IN, USER_PROFILE_UPDATED,
    CV_UPLOADED, CV_PARSED,
    AI_CONVERSATION_STARTED, AI_MESSAGE_SENT
)

logger = logging.getLogger(__name__)


# ── Job Save/Unsave Views ───────────────────────────────────────────────────────

@extend_schema(tags=["Jobs"])
class JobSaveView(APIView):
    """POST /api/v1/jobs/<slug>/save/ — Save a job for the authenticated user."""
    
    permission_classes = [IsAuthenticated, FeatureEnabled("saved_jobs")]
    
    def post(self, request, slug):
        try:
            # quality_state is authoritative for visibility, not status (status
            # is write-once-rejected by VerificationEngine and never corrected
            # back on a later successful re-verification - see Job.objects.visible()).
            job = Job.objects.visible().get(slug=slug)
        except Job.DoesNotExist:
            return Response(
                {"success": False, "data": None, "message": "Job not found.", "errors": None},
                status=status.HTTP_404_NOT_FOUND,
            )
        
        # Check if already saved
        if job.saves.filter(user=request.user).exists():
            return Response(
                {"success": True, "data": {"is_saved": True}, "message": "Job already saved.", "errors": None},
            )
        
        # Create save
        from apps.users.models import SavedJob
        SavedJob.objects.create(user=request.user, job=job)
        
        # Emit JOB_SAVED event
        try:
            emit(
                event_type=JOB_SAVED,
                category="job",
                user=request.user,
                target_type="job",
                target_id=str(job.id),
                data={"source": "job_save_view"},
                request=request,
            )
        except Exception:
            logger.warning("views.post: suppressed error", exc_info=True)
        
        return Response(
            {"success": True, "data": {"is_saved": True}, "message": "Job saved successfully.", "errors": None},
        )


@extend_schema(tags=["Jobs"])
class JobUnsaveView(APIView):
    """POST /api/v1/jobs/<slug>/unsave/ — Unsave a job for the authenticated user."""
    
    permission_classes = [IsAuthenticated, FeatureEnabled("saved_jobs")]
    
    def post(self, request, slug):
        try:
            job = Job.objects.get(slug=slug)
        except Job.DoesNotExist:
            return Response(
                {"success": False, "data": None, "message": "Job not found.", "errors": None},
                status=status.HTTP_404_NOT_FOUND,
            )
        
        # Remove save
        from apps.users.models import SavedJob
        deleted, _ = SavedJob.objects.filter(user=request.user, job=job).delete()
        
        # Emit JOB_UNSAVED event
        try:
            emit(
                event_type=JOB_UNSAVED,
                category="job",
                user=request.user,
                target_type="job",
                target_id=str(job.id),
                data={"source": "job_unsave_view"},
                request=request,
            )
        except Exception:
            logger.warning("views.post: suppressed error", exc_info=True)
        
        return Response(
            {"success": True, "data": {"is_saved": False}, "message": "Job unsaved.", "errors": None},
        )


@extend_schema(tags=["Jobs"])
class JobAskRashidView(APIView):
    """GET /api/v1/jobs/<slug>/ask-rashid/ — Get Rashid's analysis of this job (Phase 2B integration)."""
    
    permission_classes = [IsAuthenticated, FeatureEnabled("rashid")]
    
    def get(self, request, slug):
        try:
            job = Job.objects.visible().select_related("company", "source").prefetch_related("tags").get(slug=slug)
        except Job.DoesNotExist:
            return Response(
                {"success": False, "data": None, "message": "Job not found.", "errors": None},
                status=status.HTTP_404_NOT_FOUND,
            )
        
        job_data = {
            "job_id": job.id,
            "job_title": job.title,
            "company": job.company.name if job.company else None,
            "location": job.location,
            "salary_range": f"{job.salary_min} - {job.salary_max} {job.salary_currency}" if job.salary_min and job.salary_max else None,
            "skills_required": [tag.name for tag in job.tags.all()],
        }

        from apps.core.flags import refusal

        if (blocked := refusal("rashid", request)) is not None:
            return blocked
        try:
            from apps.rashid.service import RashidService
            service = RashidService(request.user)
            prompt = (
                f"Analyze this job and give career advice:\n"
                f"Title: {job.title}\n"
                f"Company: {job.company.name if job.company else 'Unknown'}\n"
                f"Location: {job.location or 'Not specified'}\n"
                f"Description: {(job.description or '')[:2000]}\n"
                f"Requirements: {(job.requirements or '')[:1000]}\n"
                f"Skills: {', '.join(tag.name for tag in job.tags.all())}"
            )
            analysis = service.generate_response(prompt, mode="general")
            job_data["rashid_analysis"] = analysis.get("response", "") if isinstance(analysis, dict) else str(analysis)
        except Exception:
            job_data["rashid_analysis"] = None

        return Response({
            "success": True,
            "data": job_data,
            "message": "",
            "errors": None,
        })


# ── Companies ──────────────────────────────────────────────────────────────────

@extend_schema(tags=["Companies"])
class CompanyListView(generics.ListCreateAPIView):
    """GET /api/v1/jobs/companies/ — List companies. POST — Create (admin)."""

    queryset = Company.objects.filter(is_active=True).order_by("name")
    pagination_class = StandardPagination
    filter_backends = [filters.SearchFilter, SafeOrderingFilter]
    search_fields = ["name", "industry"]
    ordering_fields = ["name", "industry", "created_at"]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return CompanyWriteSerializer
        return CompanySerializer

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAdminRole()]
        return [AllowAny(), FeatureEnabled("companies_directory")()]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        return Response(
            {"success": True, "data": serializer.data, "message": "Company created.", "errors": None},
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=["Companies"])
class CompanyInsightView(APIView):
    """GET /api/v1/jobs/companies/<slug>/insight/: hiring velocity, direct-apply share and our users' response rate
    (spec 14 E4, apps/jobs/company_insight.py). Public like the company page; 403 `feature_disabled` while the
    `company_insight` switch is off. The response rate is null until enough applications from enough people exist."""

    # Public and cookie-free: no authentication, so a closed switch answers 403 (never a 401 that would make the
    # client try to refresh a session it does not have).
    authentication_classes: list = []
    permission_classes = [AllowAny, FeatureEnabled(company_insight.FLAG, default=False)]

    def get(self, request, slug):
        company = Company.objects.filter(slug=slug, is_active=True).first()
        if company is None:
            return Response({"success": False, "data": None, "message": "Not found.", "errors": {"code": "not_found"}},
                            status=status.HTTP_404_NOT_FOUND)
        return Response({"success": True, "data": company_insight.build(company), "message": "", "errors": None})


@extend_schema(tags=["Companies"])
class CompanyDetailView(generics.RetrieveUpdateDestroyAPIView):
    """GET/PATCH/DELETE /api/v1/jobs/companies/<slug>/ — Company detail."""

    queryset = Company.objects.all()
    lookup_field = "slug"

    def get_serializer_class(self):
        if self.request.method in ("PATCH", "PUT"):
            return CompanyWriteSerializer
        return CompanySerializer

    def get_permissions(self):
        if self.request.method in ("PATCH", "PUT", "DELETE"):
            return [IsAdminRole()]
        return [AllowAny(), FeatureEnabled("companies_directory")()]

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance)
        return Response(
            {"success": True, "data": serializer.data, "message": "", "errors": None}
        )

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        return Response(
            {"success": True, "data": serializer.data, "message": "Company updated.", "errors": None}
        )

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        instance.is_active = False
        instance.save(update_fields=["is_active"])
        return Response(
            {"success": True, "data": None, "message": "Company deactivated.", "errors": None}
        )


# ── Sources ────────────────────────────────────────────────────────────────────
# O19-11.4: managing sources needs the sources.manage permission (rbac.py:
# Admin, Super Admin, Source Manager), not role == "admin". Only a manager sees
# paused sources and the scraper health fields; everyone else gets
# PublicSourceSerializer. Writes here are outside /admin-api/, so the
# AuditMiddleware does not see them: each one writes its own audit row.

def _can_manage_sources(user) -> bool:
    from apps.core import rbac
    return rbac.has_admin_permission(user, "sources.manage")


def _sources_manage_permission():
    from apps.core import rbac
    return rbac.HasAdminPermission("sources.manage")()


class AuditUnavailable(APIException):
    status_code = 503
    default_detail = "Audit log unavailable; the change was not saved."
    default_code = "audit_unavailable"


def _audit_source(request, action: str, source, before=None, after=None):
    """Write the audit row. record() swallows errors and returns None, so a
    None result raises: callers run this inside transaction.atomic() and the
    source write is rolled back."""
    from apps.core.audit import record
    event = record(request=request, action=action, target=f"source:{source.slug}",
                   result="allowed", before=before, after=after)
    if event is None:
        raise AuditUnavailable()


_SLUG_TRIES = 5


# Every field a manager can write through SourceSerializer.
_SOURCE_AUDIT_FIELDS = ("name", "slug", "url", "logo_url", "type", "is_active", "ats_platform",
                        "adaptive_allowed", "max_jobs_per_run", "rate_limit_override")


def _compliance_refusal(source, incoming):
    """409 source_not_compliant Response when activating `source` is refused."""
    from apps.scraper.compliance import SourceNotCompliant, assert_can_activate

    if "compliance_note" in incoming:
        source.compliance_note = incoming["compliance_note"]
    try:
        assert_can_activate(source)
    except SourceNotCompliant as exc:
        return Response(
            {"success": False, "data": None, "message": exc.reason,
             "errors": exc.as_dict(), **exc.as_dict()},
            status=status.HTTP_409_CONFLICT,
        )
    return None


def _source_snapshot(source) -> dict:
    return {f: getattr(source, f, None) for f in _SOURCE_AUDIT_FIELDS}


@extend_schema(tags=["Sources"])
class SourceListView(generics.ListCreateAPIView):
    """GET /api/v1/jobs/sources/ — List sources. POST — Create (admin).

    Public/anonymous callers only see active sources (this is a public API,
    scraper plumbing details for disabled sources shouldn't leak). An admin
    caller sees ALL sources, active or not — otherwise the admin's own
    "Pause" action (AdminSourcesManager.tsx) makes a source vanish from the
    list it just reloaded, with no way to Resume it short of Django admin
    directly. This was a real bug: pause -> source disappears -> stuck.
    """

    pagination_class = None  # small dataset, return all

    def get_serializer_class(self):
        return SourceSerializer if _can_manage_sources(self.request.user) else PublicSourceSerializer

    def get_queryset(self):
        if _can_manage_sources(self.request.user):
            return Source.objects.all().order_by("name")
        return Source.objects.filter(is_active=True).order_by("name")

    def get_permissions(self):
        if self.request.method == "POST":
            return [_sources_manage_permission()]
        return [AllowAny(), FeatureEnabled("companies_directory")()]

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(queryset, many=True)
        return Response(
            {"success": True, "data": serializer.data, "message": "", "errors": None}
        )

    def create(self, request, *args, **kwargs):
        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
        base = None
        if not data.get("slug") and data.get("name"):
            # The admin form sends name and URL only; the slug was required,
            # so "Add source" always failed with 400.
            from django.utils.text import slugify
            from apps.core.utils import make_unique_slug
            # An Arabic-only name slugifies to "", so fall back to "source".
            base = slugify(str(data["name"])) or "source"
            data["slug"] = make_unique_slug(Source, base)
        # The slug check is check-then-insert, so two parallel creates can pick
        # the same slug. The unique index decides: the loser retries with a
        # random suffix (auto slugs only), then answers 409, never 500.
        for attempt in range(_SLUG_TRIES):
            serializer = self.get_serializer(data=data)
            serializer.is_valid(raise_exception=True)
            if serializer.validated_data.get("is_active", True):
                refused = _compliance_refusal(Source(**serializer.validated_data), {})
                if refused is not None:
                    return refused
            try:
                with transaction.atomic():
                    self.perform_create(serializer)
                    _audit_source(request, "sources.create", serializer.instance,
                                  after=_source_snapshot(serializer.instance))
                break
            except IntegrityError:
                if base is None or attempt == _SLUG_TRIES - 1:
                    return Response(
                        {"success": False, "data": None, "message": "A source with this slug already exists.",
                         "errors": {"slug": ["conflict"]}},
                        status=status.HTTP_409_CONFLICT,
                    )
                data["slug"] = f"{base}-{uuid.uuid4().hex[:6]}"
        return Response(
            {"success": True, "data": serializer.data, "message": "Source created.", "errors": None},
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=["Sources"])
class SourceDetailView(generics.RetrieveUpdateDestroyAPIView):
    """GET/PATCH/DELETE /api/v1/jobs/sources/<slug>/ — Source detail."""

    lookup_field = "slug"

    def get_queryset(self):
        if _can_manage_sources(self.request.user):
            return Source.objects.all()
        return Source.objects.filter(is_active=True)

    def get_serializer_class(self):
        return SourceSerializer if _can_manage_sources(self.request.user) else PublicSourceSerializer

    def get_permissions(self):
        if self.request.method in ("PATCH", "PUT", "DELETE"):
            return [_sources_manage_permission()]
        return [AllowAny(), FeatureEnabled("companies_directory")()]

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance)
        return Response(
            {"success": True, "data": serializer.data, "message": "", "errors": None}
        )

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        before = _source_snapshot(instance)
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data.get("is_active") and not instance.is_active:
            refused = _compliance_refusal(instance, serializer.validated_data)
            if refused is not None:
                return refused
        with transaction.atomic():  # the audit row rolls the write back if it fails
            self.perform_update(serializer)
            _audit_source(request, "sources.update", serializer.instance, before=before,
                          after=_source_snapshot(serializer.instance))
        return Response(
            {"success": True, "data": serializer.data, "message": "Source updated.", "errors": None}
        )

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        before = _source_snapshot(instance)
        with transaction.atomic():
            instance.is_active = False
            instance.save(update_fields=["is_active"])
            _audit_source(request, "sources.deactivate", instance, before=before, after=_source_snapshot(instance))
        return Response(
            {"success": True, "data": None, "message": "Source deactivated.", "errors": None}
        )


# ── Tags ───────────────────────────────────────────────────────────────────────

@extend_schema(tags=["Tags"])
class TagListView(generics.ListCreateAPIView):
    """GET /api/v1/jobs/tags/ — List tags. POST — Create (admin)."""

    queryset = Tag.objects.all().order_by("name")
    serializer_class = TagSerializer
    pagination_class = None
    filter_backends = [filters.SearchFilter]
    search_fields = ["name", "category"]

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAdminRole()]
        return [AllowAny(), FeatureEnabled("companies_directory")()]

    def perform_create(self, serializer):
        from apps.core.utils import make_unique_slug
        name = serializer.validated_data["name"]
        slug = make_unique_slug(Tag, name)
        serializer.save(slug=slug)

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(queryset, many=True)
        return Response(
            {"success": True, "data": serializer.data, "message": "", "errors": None}
        )

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        return Response(
            {"success": True, "data": serializer.data, "message": "Tag created.", "errors": None},
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=["Tags"])
class TagDetailView(generics.RetrieveDestroyAPIView):
    """GET/DELETE /api/v1/jobs/tags/<slug>/ — Tag detail."""

    queryset = Tag.objects.all()
    serializer_class = TagSerializer
    lookup_field = "slug"

    def get_permissions(self):
        if self.request.method == "DELETE":
            return [IsAdminRole()]
        return [AllowAny(), FeatureEnabled("companies_directory")()]

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance)
        return Response(
            {"success": True, "data": serializer.data, "message": "", "errors": None}
        )

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        self.perform_destroy(instance)
        return Response(
            {"success": True, "data": None, "message": "Tag deleted.", "errors": None}
        )


# ── Jobs ───────────────────────────────────────────────────────────────────────

@extend_schema(tags=["Jobs"])
class JobListView(generics.ListCreateAPIView):
    """
    GET /api/v1/jobs/
    List active jobs with full filtering, search, ordering, pagination.

    Filters: q, work_mode, industry, seniority, location, company, tag, salary_min, salary_max
    Ordering: posted_at, salary_min, salary_max, title (prefix with - to reverse)
    """

    pagination_class = StandardPagination
    filter_backends = [DjangoFilterBackend, SafeOrderingFilter]
    filterset_class = JobFilter
    ordering_fields = ["posted_at", "salary_min", "salary_max", "title", "created_at"]
    ordering = ["-posted_at"]

    def get_queryset(self):
        # Public listing must respect the Job Quality Engine (quality_state),
        # not the legacy Job.status field. status is write-once-rejected by
        # VerificationEngine (set to "rejected" on a failed first pass) and
        # is NEVER corrected back on a later successful re-verification -
        # confirmed live: thousands of healthy probably_active/direct_verified
        # jobs still carry a stale status="rejected". A status="active" filter
        # here previously excluded the vast majority of real scraped jobs from
        # the public listing while Typesense search (which already used
        # quality_state correctly) returned them fine - visible site search
        # and the job list page were silently out of sync. Job.objects.visible()
        # is the single authoritative filter, already used by search/matching.
        qs = (
            public_visible_jobs()
            .select_related("company", "source")
            .prefetch_related("tags", "saves")
        )
        return qs

    def get_serializer_class(self):
        if self.request.method == "POST":
            return JobWriteSerializer
        return JobListSerializer

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAdminRole()]
        return [AllowAny(), FeatureEnabled("job_search")()]

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        prefer = request.query_params.get("prefer_country", "")
        if prefer and request.query_params.get("ordering", "-posted_at") == "-posted_at" \
                and is_enabled("country_first_jobs", user=request.user, default=False):
            queryset = country_first(queryset, prefer)
        page = self.paginate_queryset(queryset)
        serializer = self.get_serializer(page or queryset, many=True)
        if page is not None:
            response = self.get_paginated_response(serializer.data)
        else:
            response = Response({"success": True, "data": serializer.data, "message": "", "errors": None})

        try:
            q = request.query_params.get("q", "")
            emit(
                event_type=SEARCH_PERFORMED,
                category="search",
                user=request.user if request.user.is_authenticated else None,
                target_type="search",
                target_id="job_search",
                data={
                    "query": q,
                    "filters": {k: v for k, v in request.query_params.items() if k != "q"},
                    "results_count": queryset.count(),
                },
                request=request,
            )
        except Exception:
            logger.warning("views.list: suppressed error", exc_info=True)

        return response

    def create(self, request, *args, **kwargs):
        serializer = JobWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        job = serializer.save()
        out = JobDetailSerializer(job, context={"request": request})
        return Response(
            {"success": True, "data": out.data, "message": "Job created.", "errors": None},
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=["Jobs"])
class JobDetailView(generics.RetrieveUpdateDestroyAPIView):
    """GET/PATCH/DELETE /api/v1/jobs/<slug>/ — Job detail with view tracking."""

    queryset = Job.objects.select_related("company", "source").prefetch_related(
        "tags", "also_on_sources", "saves"
    )
    lookup_field = "slug"

    def get_serializer_class(self):
        if self.request.method in ("PATCH", "PUT"):
            return JobWriteSerializer
        return JobDetailSerializer

    def get_permissions(self):
        if self.request.method in ("PATCH", "PUT", "DELETE"):
            return [IsAdminRole()]
        return [AllowAny(), FeatureEnabled("job_search")()]

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        # Emit JOB_VIEWED event
        try:
            emit(
                event_type=JOB_VIEWED,
                category="job",
                user=request.user if request.user.is_authenticated else None,
                target_type="job",
                target_id=str(instance.id),
                data={"source": "job_detail"},
                request=request,
            )
        except Exception:
            logger.warning("views.retrieve: suppressed error", exc_info=True)
        # Increment denormalized counter
        try:
            Job.objects.filter(pk=instance.pk).update(view_count=instance.view_count + 1)
        except Exception:
            logger.warning("views.retrieve: suppressed error", exc_info=True)
        serializer = self.get_serializer(instance, context={"request": request})
        return Response(
            {"success": True, "data": serializer.data, "message": "", "errors": None}
        )

    def perform_update(self, serializer):
        # P01: staff job edits leave an audit row with target job:<id> (read by the console's History tab).
        from apps.core.audit import record

        before = {"status": serializer.instance.status}
        super().perform_update(serializer)
        record(request=self.request, action="job.update", target=f"job:{serializer.instance.pk}",
               status_code=200, before=before,
               after={"status": serializer.instance.status, "fields": sorted(self.request.data.keys())})

    def destroy(self, request, *args, **kwargs):
        from apps.core.audit import record

        instance = self.get_object()
        before = {"status": instance.status}
        instance.status = "archived"
        instance.quality_state = "archived"
        instance.save(update_fields=["status", "quality_state"])
        record(request=request, action="job.archive", target=f"job:{instance.pk}", status_code=200,
               before=before, after={"status": "archived"})
        return Response(
            {"success": True, "data": None, "message": "Job archived.", "errors": None}
        )


def _assisted_apply_spec(request):
    data = request.data if hasattr(request.data, "get") else {}
    return [("assisted_apply", 1)] if data.get("channel") == "assisted" else []


@extend_schema(tags=["Jobs"])
class JobApplyView(APIView):
    """POST /api/v1/jobs/<slug>/apply/ — Track the apply click; return where Apply goes (verified employer URL first)."""

    # Spec 06 req 3.2: the assisted (extension) channel counts against the plan's assisted_apply
    # limit. Inert while entitlement enforcement is off; plain external clicks are never counted.
    permission_classes = [AllowAny, RequiresFeatureFor(_assisted_apply_spec), FeatureEnabled("direct_apply_link")]

    def post(self, request, slug):
        try:
            job = Job.objects.visible().select_related("source").get(slug=slug)
        except Job.DoesNotExist:
            return Response(
                {"success": False, "data": None, "message": "Job not found.", "errors": None},
                status=status.HTTP_404_NOT_FOUND,
            )
        # Spec 06 req 3.2: the CV the user picked in the Apply review step (their own Resume only).
        cv_id = None
        raw_cv = request.data.get("cv_id")
        if raw_cv and request.user.is_authenticated:
            from apps.resume.models import Resume

            try:
                cv_id = str(Resume.objects.filter(uuid=raw_cv, user=request.user).values_list("uuid", flat=True).first() or "") or None
            except (ValueError, TypeError, ValidationError):
                cv_id = None
        # Spec 06 task 6: remember the click of a signed-in user and ask 2 hours later if they finished.
        click_id = None
        if job.can_apply_direct:
            from apps.jobs.apply_tracking import record_click

            try:
                click = record_click(request.user, job, str(request.data.get("channel", "external")))
                click_id = click.pk if click else None
            except Exception:
                click_id = None
        # Emit JOB_APPLIED event (carries the click id and the chosen CV id)
        try:
            emit(
                event_type=JOB_APPLIED,
                category="job",
                user=request.user if request.user.is_authenticated else None,
                target_type="job",
                target_id=str(job.id),
                data={"source": "job_apply_view", "click_id": click_id, "cv_id": cv_id},
                request=request,
            )
        except Exception:
            logger.warning("views.post: suppressed error", exc_info=True)
        # Increment denormalized counter
        try:
            Job.objects.filter(pk=job.pk).update(click_count=job.click_count + 1)
        except Exception:
            logger.warning("views.post: suppressed error", exc_info=True)
        payload = {
            # O19-8.2: the verified employer URL when there is one;
            # otherwise no apply URL at all (never an unverified link).
            "source_url": job.public_apply_url,
            "direct": job.has_verified_direct_apply,
        }
        if click_id is not None:
            payload["click_id"] = click_id  # only for a signed-in, tracked click
            payload["cv_id"] = cv_id
        return Response(
            {
                "success": True,
                "data": payload,
                "message": "Redirect URL ready.",
                "errors": None,
            }
        )


@extend_schema(tags=["Jobs"])
class SimilarJobsView(generics.ListAPIView):
    """GET /api/v1/jobs/<slug>/similar/ — Get similar jobs."""

    serializer_class = JobListSerializer
    permission_classes = [AllowAny, FeatureEnabled("semantic_search")]
    pagination_class = None

    def list(self, request, *args, **kwargs):
        # Emit SEARCH_RESULT_CLICKED event
        try:
            job_slug = self.kwargs.get("slug")
            emit(
                event_type=SEARCH_RESULT_CLICKED,
                category="search",
                user=request.user if request.user.is_authenticated else None,
                target_type="job",
                target_id=job_slug,
                data={"source": "similar_jobs"},
                request=request,
            )
        except Exception:
            logger.warning("views.list: suppressed error", exc_info=True)
        
        queryset = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(queryset, many=True)
        return Response(
            {"success": True, "data": serializer.data, "message": "", "errors": None}
        )

    def get_queryset(self):
        slug = self.kwargs["slug"]
        try:
            job = Job.objects.get(slug=slug)
        except Job.DoesNotExist:
            return Job.objects.none()
        return (
            public_visible_jobs()
            .exclude(pk=job.pk)
            .filter(industry=job.industry)
            .select_related("company", "source")
            .prefetch_related("tags", "saves")[:6]
        )

@extend_schema(tags=["Jobs"])
class JobApplyFollowupView(APIView):
    """POST /api/v1/jobs/<slug>/apply-followup/ {click_id, finished}: the answer to "Did you finish applying?"."""

    permission_classes = [IsAuthenticated, FeatureEnabled("direct_apply_link")]

    def post(self, request, slug):
        from apps.jobs.apply_tracking import answer_followup

        try:
            click_id = int(request.data.get("click_id"))
        except (TypeError, ValueError):
            click_id = None
        finished = request.data.get("finished")
        if click_id is None or not isinstance(finished, bool):
            return Response(
                {"success": False, "data": None, "message": "click_id and finished are required.", "errors": None},
                status=status.HTTP_400_BAD_REQUEST,
            )
        owned = Job.objects.filter(slug=slug, apply_clicks__pk=click_id, apply_clicks__user=request.user).exists()
        result = answer_followup(request.user, click_id, finished) if owned else None
        if result is None:
            return Response(
                {"success": False, "data": None, "message": "Not found.", "errors": None},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response({"success": True, "data": result, "message": "", "errors": None})


class TrackerBoardView(APIView):
    """GET /api/v1/jobs/tracker/: the signed-in user's own application board (FT-05)."""

    permission_classes = [IsAuthenticated, FeatureEnabled("applications_tracker")]

    def get(self, request):
        from apps.jobs.tracker import STAGES, board
        from apps.jobs.serializers import TrackerCardSerializer

        cards = TrackerCardSerializer(board(request.user), many=True).data
        return Response({"success": True, "data": {"stages": STAGES, "cards": cards}, "message": "", "errors": None})


class TrackerOutcomesView(APIView):
    """GET /api/v1/jobs/tracker/outcomes/: the signed-in user's own response rate by CV and by source (spec 14 E3).

    A rate is null while fewer than `min_sample` applications are behind it. Only the user's own board is read."""

    permission_classes = [IsAuthenticated, FeatureEnabled("applications_tracker")]

    def get(self, request):
        from apps.jobs.tracker import outcomes

        return Response({"success": True, "data": outcomes(request.user), "message": "", "errors": None})


class TrackerCardView(APIView):
    """PATCH /api/v1/jobs/tracker/<id>/ {stage?, notes?, reminder_at?}: only the owner's cards exist for this route."""

    permission_classes = [IsAuthenticated, FeatureEnabled("applications_tracker")]

    def patch(self, request, pk):
        from apps.jobs.serializers import TrackerCardSerializer, TrackerCardUpdateSerializer
        from apps.jobs.tracker import update_card

        ser = TrackerCardUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        card = update_card(request.user, pk, ser.validated_data)
        if card is None:
            return Response({"success": False, "data": None, "message": "Not found.", "errors": None},
                            status=status.HTTP_404_NOT_FOUND)
        return Response({"success": True, "data": TrackerCardSerializer(card).data, "message": "", "errors": None})


class ApplyClickPendingView(APIView):
    """GET /api/v1/jobs/apply-clicks/pending/: jobs the user opened Apply on but never answered ("Did you apply?").

    The answer goes to POST /jobs/<slug>/apply-followup/ {click_id, finished}.
    """

    permission_classes = [IsAuthenticated, FeatureEnabled("direct_apply_link")]  # P06 kill switch, seeded ON

    def get(self, request):
        from apps.jobs.apply_tracking import pending_clicks

        rows = [
            {"click_id": c.pk, "clicked_at": c.clicked_at.isoformat(), "channel": c.channel,
             "job": {"slug": c.job.slug, "title": c.job.title, "company_name": c.job.company.name}}
            for c in pending_clicks(request.user)
        ]
        return Response({"success": True, "data": rows, "message": "", "errors": None})


class ExtensionConfirmThrottle(UserRateThrottle):
    """30 confirmations an hour per user: a real person finishes only a few applications."""

    scope = "extension_confirm"

    def get_rate(self):
        return "30/hour"


class ApplyClickConfirmView(APIView):
    """POST /api/v1/jobs/apply-clicks/confirm/ {host, click_id?}: the extension saw the ATS confirmation page.

    Extension token auth (scope autofill_log). Sends the page host only, never form contents. Idempotent.
    """

    throttle_classes = [ExtensionConfirmThrottle]

    def get_authenticators(self):
        from apps.accounts.extension_tokens import ExtensionTokenAuthentication

        return [ExtensionTokenAuthentication()]

    def get_permissions(self):
        return [IsAuthenticated(), FeatureEnabled("direct_apply_link")()]

    def post(self, request):
        from apps.core.audit import record
        from apps.jobs.apply_tracking import AMBIGUOUS, confirm_click

        token = request.auth
        if token is None or not token.has_scope("autofill_log"):
            return Response({"success": False, "data": None, "message": "Token scope missing.",
                             "errors": {"code": "scope_required"}}, status=status.HTTP_403_FORBIDDEN)
        host = str(request.data.get("host") or "")[:255]
        path = str(request.data.get("path") or "")[:500]
        raw_id = request.data.get("click_id")
        try:
            click_id = int(raw_id) if raw_id not in (None, "") else None
        except (TypeError, ValueError):
            return Response({"success": False, "data": None, "message": "click_id must be a number.",
                             "errors": None}, status=status.HTTP_400_BAD_REQUEST)
        result = confirm_click(request.user, host, path, click_id)
        if result is AMBIGUOUS:
            return Response({"success": False, "data": None,
                             "message": "More than one recent Apply click matches this page; confirm it in the app.",
                             "errors": {"code": "ambiguous_click"}}, status=status.HTTP_409_CONFLICT)
        if result is None:
            return Response({"success": False, "data": None, "message": "No recent Apply click matches this page.",
                             "errors": {"code": "no_matching_click"}}, status=status.HTTP_404_NOT_FOUND)
        if not result["already"]:
            try:
                from apps.events.emitter import emit
                from apps.events.types import JOB_APPLY_CONFIRMED

                emit(event_type=JOB_APPLY_CONFIRMED, category="job", user=request.user, target_type="job",
                     target_id=result["job_slug"],
                     data={"click_id": result["click_id"], "host": host, "path": path, "source": "extension"})
            except Exception:
                logger.warning("views.post: suppressed error", exc_info=True)
            record(request=request, actor=request.user, action="jobs.apply_click.confirm",
                   target=f"apply_click:{result['click_id']}", result="allowed", status_code=200,
                   reason="extension saw the ATS confirmation page", after={"host": host, "path": path})
        return Response({"success": True, "data": result, "message": "", "errors": None})


class JobSubmitApplicationView(APIView):
    """POST /api/v1/jobs/<slug>/submit-application/ — Submit an on-platform application with custom form responses."""

    permission_classes = [IsAuthenticated]

    def post(self, request, slug):
        try:
            job = Job.objects.visible().select_related("source", "employer_posting").get(slug=slug)
        except Job.DoesNotExist:
            return Response(
                {"success": False, "data": None, "message": "Job not found.", "errors": None},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Spec 06 task 4: free kill switch for one-click Quick Apply (default on when no row exists).
        from apps.core.flags import is_enabled

        if not is_enabled("native_quick_apply", user=request.user, default=True):
            return Response(
                {
                    "success": False, "data": None,
                    "message": "Quick Apply is switched off right now.",
                    "errors": {"code": "feature_disabled"},
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        # O19-8.3: an on-platform application is only for a job an employer
        # posted here and keeps open (its JobPosting is published). A scraped
        # job has no employer on the platform to receive it, so saying
        # "submitted" would be a false claim. Those jobs apply on the
        # verified employer page only (O19-8.2).
        if not job.offers_on_platform_apply:
            return Response(
                {
                    "success": False,
                    "data": None,
                    "message": "This job does not take applications on E-Career. Apply on the employer page.",
                    "errors": {"code": "on_platform_apply_not_offered"},
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        # Check if already applied
        from apps.employers.models import JobApplication
        if JobApplication.objects.filter(user=request.user, job=job).exists():
            return Response(
                {"success": False, "data": None, "message": "You have already applied to this job.", "errors": None},
                status=status.HTTP_400_BAD_REQUEST,
            )

        custom_form_responses = request.data.get("custom_form_responses", {})
        # Handle case where responses are sent as JSON string (multipart/form-data)
        if isinstance(custom_form_responses, str):
            import json
            try:
                custom_form_responses = json.loads(custom_form_responses)
            except (json.JSONDecodeError, TypeError):
                custom_form_responses = {}

        # Get custom form fields schema from the linked employer posting
        custom_form_fields = []
        try:
            if hasattr(job, 'employer_posting') and job.employer_posting:
                custom_form_fields = job.employer_posting.custom_form_fields or []
        except Exception:
            logger.warning("views.post: suppressed error", exc_info=True)

        # Validate required fields (knockout fields are implicitly required)
        validation_errors = {}
        for field in custom_form_fields:
            field_id = field.get("id")
            is_required = field.get("required") or field.get("knockout_value") is not None
            if is_required and field_id:
                val = custom_form_responses.get(field_id)
                if val is None or val == "" or (isinstance(val, list) and len(val) == 0):
                    validation_errors[field_id] = f"{field.get('label', field_id)} is required"

        if validation_errors:
            return Response(
                {"success": False, "data": None, "message": "Validation failed.", "errors": validation_errors},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Evaluate knockout rules
        application_status = "applied"
        knockout_reason = ""
        knockout_results = []

        for field in custom_form_fields:
            knockout_value = field.get("knockout_value")
            if knockout_value is None:
                continue

            field_id = field.get("id")
            user_answer = custom_form_responses.get(field_id)

            # Normalize comparison: convert both to strings for comparison
            user_answer_str = str(user_answer).lower().strip() if user_answer is not None else ""
            knockout_value_str = str(knockout_value).lower().strip()

            # For yes_no fields, handle boolean values
            if field.get("type") == "yes_no":
                # True/true/"true" -> "yes", False/false/"false" -> "no"
                if isinstance(user_answer, bool):
                    user_answer_str = "yes" if user_answer else "no"
                elif user_answer_str in ("true", "1"):
                    user_answer_str = "yes"
                elif user_answer_str in ("false", "0"):
                    user_answer_str = "no"

            if user_answer_str == knockout_value_str:
                application_status = "rejected"
                knockout_reason = f"Auto-rejected: answer to '{field.get('label', field_id)}' matched knockout value"
                knockout_results.append({
                    "field_id": field_id,
                    "field_label": field.get("label", ""),
                    "user_answer": str(user_answer),
                    "knockout_value": str(knockout_value),
                })

        # Handle CV file upload — directive item 16: this upload path
        # previously bypassed apps.core.upload_security entirely (no
        # extension/size/magic-byte check, no malware scan) even though it
        # accepts the same kind of file (a resume/CV) as the primary CV
        # upload endpoint. Route it through the identical validation +
        # ClamAV scan used by CVUploadSerializer so there is exactly one
        # validation pipeline for every CV-like upload on the platform.
        cv_file = request.FILES.get("cv_file")
        if cv_file:
            from apps.core.upload_security import upload_validator, scan_stream_for_malware

            is_valid, error_msg = upload_validator.validate(cv_file)
            if not is_valid:
                return Response(
                    {"success": False, "data": None, "message": error_msg, "errors": None},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            scan_result = scan_stream_for_malware(cv_file)
            if not scan_result.clean:
                detail = scan_result.threat or scan_result.error or "scan failed"
                return Response(
                    {"success": False, "data": None,
                     "message": f"File rejected by malware scanner: {detail}", "errors": None},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # Create the application
        application = JobApplication.objects.create(
            user=request.user,
            job=job,
            custom_form_responses=custom_form_responses,
            status=application_status,
            cv_snapshot=cv_file,
        )

        # Emit JOB_APPLIED event
        try:
            emit(
                event_type=JOB_APPLIED,
                category="job",
                user=request.user,
                target_type="job",
                target_id=str(job.id),
                data={
                    "source": "submit_application",
                    "application_id": application.id,
                    "knockout_results": knockout_results,
                },
                request=request,
            )
        except Exception:
            logger.warning("views.post: suppressed error", exc_info=True)

        response_data = {
            "application_id": application.id,
            "status": application_status,
            "applied_at": application.applied_at.isoformat() if application.applied_at else None,
        }

        if application_status == "rejected":
            response_data["knockout_reason"] = knockout_reason
            response_data["knockout_results"] = knockout_results

        return Response(
            {
                "success": True,
                "data": response_data,
                "message": "Application submitted successfully.",
                "errors": None,
            },
            status=status.HTTP_201_CREATED,
        )


from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from apps.payments.entitlements import RequiresFeature
from django.shortcuts import get_object_or_404

@api_view(['GET'])
@permission_classes([IsAuthenticated, RequiresFeature("match_explanation", cost=0), FeatureEnabled("match_explanation")])
def match_explanation(request, job_id):
    """Explain why this job matches the user (F4)"""
    job = get_object_or_404(Job, uuid=job_id)
    user = request.user
    
    from apps.matching import interface

    profile = interface.profile_for(user)
    if profile is None:
        return Response({"overall_score": None, "breakdown": {}, "top_reasons": [], "gaps": [], "code": "no_profile"})
    result = interface.score(profile, job)
    parts = dict(result.breakdown)
    skills = parts.pop("skills", {})
    return Response({
        "overall_score": round(result.overall_score),
        "breakdown": {
            "skill_match": {"score": skills.get("score", 0), "matched": result.matched_requirements,
                            "missing": result.missing_requirements},
            **{key: {"score": part["score"], "reason": part["reasoning"]} for key, part in parts.items()},
        },
        "top_reasons": result.strengths[:3],
        "gaps": result.missing_requirements[:5],
    })

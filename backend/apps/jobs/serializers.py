from datetime import datetime, time, timezone

from rest_framework import serializers
from django.contrib.humanize.templatetags.humanize import naturaltime
from apps.jobs.models import Company, Source, Tag, Job, JobTag
import logging

logger = logging.getLogger(__name__)


class CompanySerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = [
            "id", "uuid", "name", "slug", "logo_url", "snippet",
            "about", "industry", "website", "is_active", "created_at",
            # additive (company page): size and the admin verification badge
            "size", "is_verified",
        ]
        read_only_fields = ["id", "uuid", "created_at"]


class CompanyWriteSerializer(serializers.ModelSerializer):
    slug = serializers.SlugField(required=False, allow_blank=True)

    class Meta:
        model = Company
        fields = ["name", "slug", "logo_url", "snippet", "about", "industry", "website", "is_active"]

    def validate(self, attrs):
        from apps.core.utils import make_unique_slug
        if not self.instance and not attrs.get("slug"):
            attrs["slug"] = make_unique_slug(Company, attrs["name"])
        return attrs


class SourceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Source
        fields = [
            "id", "uuid", "name", "slug", "url", "logo_url", "type", "is_active", "created_at",
            # §6 admin control plane: lifecycle/health fields so AdminSourcesManager
            # can show real status instead of just is_active true/false.
            "ats_platform", "lifecycle_state", "last_run_at", "last_run_status",
            "jobs_found_last_run", "jobs_added_last_run", "error_count",
            "consecutive_zero_yield_runs", "historical_average_jobs",
            "last_success_at", "last_failure_at", "last_nonzero_at",
            "adaptive_allowed", "max_jobs_per_run", "rate_limit_override",
            "compliance_note", "robots_allowed", "robots_checked_at",
        ]
        read_only_fields = [
            "robots_allowed", "robots_checked_at",
            "id", "uuid", "created_at", "lifecycle_state", "last_run_at",
            "last_run_status", "jobs_found_last_run", "jobs_added_last_run",
            "error_count", "consecutive_zero_yield_runs", "historical_average_jobs",
            "last_success_at", "last_failure_at", "last_nonzero_at",
        ]


class PublicSourceSerializer(serializers.ModelSerializer):
    """O19-11.4: what anyone may see about a source. Scraper health, run
    counts, errors and rate limits stay with sources.manage (SourceSerializer)."""

    class Meta:
        model = Source
        fields = ["id", "uuid", "name", "slug", "url", "logo_url", "type", "is_active"]
        read_only_fields = fields


class TagSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tag
        fields = ["id", "uuid", "name", "slug", "category", "created_at"]
        read_only_fields = ["id", "uuid", "slug", "created_at"]



def _public_status(job) -> str:
    """CAR-002: the stored `status` is written once by the first verification
    pass (often "rejected") and never updated; visibility comes from
    `quality_state`. Public payloads show a value derived from quality_state."""
    return "active" if job.quality_state in Job.QUALITY_VISIBLE_STATES else "inactive"

def _raw_source_url(serializer, obj):
    """The raw listing URL (often a job board) only for sources.manage holders;
    null for everyone else. Apply never uses it (O19-8.2: direct_apply_url)."""
    from apps.core import rbac
    request = serializer.context.get("request")
    user = getattr(request, "user", None)
    return obj.source_url if rbac.has_admin_permission(user, "sources.manage") else None


def _trust_for(serializer, obj):
    """Spec 14 E1: the trust block (still open, checked N hours ago, repost count, ghost warning), or None while the
    `job_trust_signals` switch is OFF (default OFF, also when the row does not exist)."""
    from apps.core.flags import is_enabled
    from apps.jobs import trust

    request = serializer.context.get("request")
    if not is_enabled(trust.SWITCH, user=getattr(request, "user", None), default=False):
        return None
    return trust.trust_signals(obj)


class JobListSerializer(serializers.ModelSerializer):
    """Compact serializer for job list views."""
    status = serializers.SerializerMethodField()
    source_url = serializers.SerializerMethodField()
    trust = serializers.SerializerMethodField()

    def get_trust(self, obj):
        return _trust_for(self, obj)

    def get_source_url(self, obj):
        return _raw_source_url(self, obj)

    def get_status(self, obj):
        return _public_status(obj)

    company_name = serializers.CharField(source="company.name", read_only=True)
    company_logo = serializers.CharField(source="company.logo_url", read_only=True)
    company_slug = serializers.SlugField(source="company.slug", read_only=True)
    source_name = serializers.CharField(source="source.name", read_only=True, allow_null=True)
    source_logo = serializers.CharField(source="source.logo_url", read_only=True, allow_null=True)
    tags = TagSerializer(many=True, read_only=True)
    is_saved = serializers.SerializerMethodField()
    match_score = serializers.SerializerMethodField()
    salary_display = serializers.SerializerMethodField()
    posted_ago = serializers.SerializerMethodField()
    employment_type = serializers.CharField(read_only=True, allow_null=True)
    legitimacy_score = serializers.FloatField(read_only=True, allow_null=True)
    can_apply_direct = serializers.BooleanField(read_only=True)
    posted_at_is_known = serializers.BooleanField(read_only=True)

    class Meta:
        model = Job
        fields = [
            "id", "uuid", "title", "slug",
            "company_name", "company_logo", "company_slug",
            "location", "location_type", "industry", "experience_level",
            "salary_min", "salary_max", "salary_currency", "salary_display",
            "tags", "source_name", "source_logo", "source_url",
            "posted_at", "posted_ago", "posted_at_is_known", "deadline", "status", "is_saved",
            "match_score", "employment_type", "legitimacy_score",
            "work_arrangement", "can_apply_direct", "trust",
        ]
        read_only_fields = fields

    def get_is_saved(self, obj):
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return False
        return obj.saves.filter(user=request.user).exists()

    def get_match_score(self, obj):
        """Calculate job match percentage for authenticated users with profiles"""
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return None
        
        try:
            from apps.profiles.models import UserProfile
            profile = request.user.userprofile
            from apps.profiles.services import MatchingService
            matcher = MatchingService()
            score = matcher.calculate_match_score(profile, obj)
            return round(score, 1)
        except Exception:
            return None

    def get_salary_display(self, obj):
        """Format salary for display"""
        if not obj.salary_min and not obj.salary_max:
            return None
        
        currency = obj.salary_currency or 'EGP'
        
        if obj.salary_min and obj.salary_max:
            return f"{currency} {obj.salary_min:,.0f} - {obj.salary_max:,.0f}"
        elif obj.salary_min:
            return f"{currency} {obj.salary_min:,.0f}+"
        elif obj.salary_max:
            return f"Up to {currency} {obj.salary_max:,.0f}"
        return None

    def get_posted_ago(self, obj):
        """Human-readable time since posting"""
        if obj.posted_at:
            dt = datetime.combine(obj.posted_at, time.min, tzinfo=timezone.utc)
            return naturaltime(dt)
        return None


class JobDetailSerializer(serializers.ModelSerializer):
    """Full serializer for job detail view."""
    status = serializers.SerializerMethodField()

    def get_status(self, obj):
        return _public_status(obj)

    def get_also_on_sources(self, obj):
        # Only active sources; filtered in Python so the view's prefetch is reused.
        active = [s for s in obj.also_on_sources.all() if s.is_active]
        return PublicSourceSerializer(active, many=True, context=self.context).data

    company = CompanySerializer(read_only=True)
    source = PublicSourceSerializer(read_only=True)  # O19-11.4: no scraper health on public jobs
    tags = TagSerializer(many=True, read_only=True)
    also_on_sources = serializers.SerializerMethodField()
    is_saved = serializers.SerializerMethodField()
    match_score = serializers.SerializerMethodField()
    match_breakdown = serializers.SerializerMethodField()
    salary_display = serializers.SerializerMethodField()
    posted_ago = serializers.SerializerMethodField()
    similar_jobs = serializers.SerializerMethodField()
    employment_type = serializers.CharField(read_only=True, allow_null=True)
    legitimacy_score = serializers.FloatField(read_only=True, allow_null=True)
    can_apply_direct = serializers.BooleanField(read_only=True)
    posted_at_is_known = serializers.BooleanField(read_only=True)
    legitimacy_flags = serializers.JSONField(read_only=True)
    # O19-8.2: the employer URL only when verified; never an unverified one.
    direct_apply_url = serializers.URLField(source="public_apply_url", read_only=True, allow_null=True)
    apply_url_verified = serializers.BooleanField(read_only=True)
    apply_url_checked_at = serializers.SerializerMethodField()
    trust = serializers.SerializerMethodField()

    def get_trust(self, obj):
        return _trust_for(self, obj)

    def get_apply_url_checked_at(self, obj):
        """O19-8.2/8.4: the check date only for a verified employer URL; else null."""
        return obj.apply_url_checked_at if obj.has_verified_direct_apply else None

    custom_form_fields = serializers.SerializerMethodField()
    # Judges PR 67 follow-up: the raw listing URL (often a job board) is not
    # shown to visitors; only source managers see it. Apply uses the verified
    # employer URL (direct_apply_url) and nothing else.
    source_url = serializers.SerializerMethodField()

    def get_source_url(self, obj):
        return _raw_source_url(self, obj)

    # O19-8.3: true only when E-Career itself takes the application.
    on_platform_apply = serializers.BooleanField(source="offers_on_platform_apply", read_only=True)
    # Spec 06 task 1: the job page v2 switch (default OFF) and the company's open role count.
    new_job_page = serializers.SerializerMethodField()
    company_open_roles = serializers.SerializerMethodField()

    def get_new_job_page(self, obj):
        from apps.core.flags import is_enabled

        request = self.context.get("request")
        user = getattr(request, "user", None)
        return is_enabled("new_job_page", user=user, default=False)

    # Spec 06 task 4: kill switches the page reads (free, default on). Enforced again on the server.
    native_quick_apply = serializers.SerializerMethodField()
    assisted_apply = serializers.SerializerMethodField()

    def _flag_on(self, key):
        from apps.core.flags import is_enabled

        request = self.context.get("request")
        return is_enabled(key, user=getattr(request, "user", None), default=True)

    def get_native_quick_apply(self, obj):
        return bool(obj.offers_on_platform_apply) and self._flag_on("native_quick_apply")

    def get_assisted_apply(self, obj):
        return bool(obj.can_apply_direct) and self._flag_on("assisted_apply")

    # Spec 06 task 2: the cached AI summary in the page language, or null (never generated per view).
    ai_summary = serializers.SerializerMethodField()

    def get_ai_summary(self, obj):
        if not self.get_new_job_page(obj):
            return None
        from apps.jobs import job_summary

        request = self.context.get("request")
        language = job_summary.normalise_language(request.query_params.get("lang") if request else None)
        if job_summary.get_cached(obj, language) is None:
            job_summary.queue_summary(obj, language)
            return None
        row = job_summary.get_published(obj, language)  # P01: a draft is not shown until staff approve it
        if row is None:
            return None
        return {"text": row.summary, "language": row.language, "generated_at": row.generated_at, "is_ai": True}

    # P05: page-v2 facts. All null while new_job_page is off or when the data does not exist.
    salary_estimate = serializers.SerializerMethodField()
    company_snapshot = serializers.SerializerMethodField()
    fit_skills = serializers.SerializerMethodField()

    def get_salary_estimate(self, obj):
        if not self.get_new_job_page(obj):
            return None
        from apps.jobs import job_page_facts

        return job_page_facts.salary_estimate(obj)

    def get_company_snapshot(self, obj):
        if not self.get_new_job_page(obj):
            return None
        from apps.jobs import job_page_facts

        return job_page_facts.company_snapshot(obj.company, self.get_company_open_roles(obj))

    def get_fit_skills(self, obj):
        if not self.get_new_job_page(obj):
            return None
        from apps.jobs import job_page_facts

        request = self.context.get("request")
        return job_page_facts.fit_skills(getattr(request, "user", None), obj)

    def get_company_open_roles(self, obj):
        if not obj.company_id:
            return None
        return Job.objects.visible().filter(company_id=obj.company_id).count()

    class Meta:
        model = Job
        fields = [
            "id", "uuid", "title", "slug",
            "company", "location", "location_type",
            "industry", "experience_level", "description", "description_html",
            "tags", "salary_min", "salary_max", "salary_currency", "salary_display",
            "source", "also_on_sources", "source_url", "direct_apply_url", "apply_url_verified",
            "apply_url_checked_at",
            "posted_at", "posted_ago", "posted_at_is_known", "deadline", "status",
            "view_count", "click_count", "is_saved",
            "match_score", "match_breakdown", "similar_jobs",
            "employment_type", "legitimacy_score", "legitimacy_flags",
            "custom_form_fields", "on_platform_apply", "work_arrangement", "can_apply_direct",
            "new_job_page", "company_open_roles", "ai_summary", "native_quick_apply", "assisted_apply",
            "salary_estimate", "company_snapshot", "fit_skills", "trust",
            "created_at", "updated_at",
        ]
        read_only_fields = fields

    def get_is_saved(self, obj):
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return False
        return obj.saves.filter(user=request.user).exists()

    def get_match_score(self, obj):
        """Calculate job match percentage for authenticated users with profiles"""
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return None
        
        try:
            from apps.profiles.models import UserProfile
            profile = request.user.userprofile
            from apps.profiles.services import MatchingService
            matcher = MatchingService()
            score = matcher.calculate_match_score(profile, obj)
            return round(score, 1)
        except Exception:
            return None

    def get_match_breakdown(self, obj):
        """Detailed breakdown of match score"""
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return None
        
        try:
            from apps.profiles.models import UserProfile
            profile = request.user.userprofile
            from apps.profiles.services import MatchingService
            matcher = MatchingService()
            breakdown = matcher.get_match_breakdown(profile, obj)
            return breakdown
        except Exception:
            return None

    def get_salary_display(self, obj):
        """Format salary for display"""
        if not obj.salary_min and not obj.salary_max:
            return None
        
        currency = obj.salary_currency or 'EGP'
        
        if obj.salary_min and obj.salary_max:
            return f"{currency} {obj.salary_min:,.0f} - {obj.salary_max:,.0f}"
        elif obj.salary_min:
            return f"{currency} {obj.salary_min:,.0f}+"
        elif obj.salary_max:
            return f"Up to {currency} {obj.salary_max:,.0f}"
        return None

    def get_posted_ago(self, obj):
        """Human-readable time since posting"""
        if obj.posted_at:
            dt = datetime.combine(obj.posted_at, time.min, tzinfo=timezone.utc)
            return naturaltime(dt)
        return None

    def get_similar_jobs(self, obj):
        """Get 5 similar jobs based on industry and tags"""
        # visible() (quality_state), not the stale stored status (CAR-002).
        similar = Job.objects.visible().filter(
            industry=obj.industry
        ).exclude(
            id=obj.id
        ).select_related(
            "company", "source"
        ).prefetch_related("tags")[:5]

        return JobListSerializer(
            similar,
            many=True,
            context=self.context
        ).data

    def get_custom_form_fields(self, obj):
        """Get custom application form fields from linked employer posting."""
        try:
            if hasattr(obj, 'employer_posting') and obj.employer_posting:
                return obj.employer_posting.custom_form_fields or []
        except Exception:
            logger.warning("serializers.get_custom_form_fields: suppressed error", exc_info=True)
        return []


class JobWriteSerializer(serializers.ModelSerializer):
    """Serializer for creating/updating jobs (admin)."""

    slug = serializers.SlugField(required=False, allow_blank=True)
    tag_ids = serializers.ListField(
        child=serializers.IntegerField(), write_only=True, required=False
    )
    also_on_source_ids = serializers.ListField(
        child=serializers.IntegerField(), write_only=True, required=False
    )

    class Meta:
        model = Job
        fields = [
            "title", "slug", "company", "location", "location_type",
            "industry", "experience_level", "description",
            "salary_min", "salary_max", "salary_currency",
            "source", "source_url", "posted_at", "deadline", "status",
            "employment_type", "work_arrangement",
            "tag_ids", "also_on_source_ids",
        ]

    def validate(self, attrs):
        from apps.core.utils import make_unique_slug
        if not self.instance and not attrs.get("slug"):
            attrs["slug"] = make_unique_slug(Job, attrs["title"])
        return attrs

    def create(self, validated_data):
        tag_ids = validated_data.pop("tag_ids", [])
        also_on_ids = validated_data.pop("also_on_source_ids", [])
        job = Job.objects.create(**validated_data)
        if tag_ids:
            tags = Tag.objects.filter(pk__in=tag_ids)
            for tag in tags:
                JobTag.objects.get_or_create(job=job, tag=tag)
        if also_on_ids:
            from apps.jobs.models import JobAlsoOnSource
            sources = Source.objects.filter(pk__in=also_on_ids)
            for src in sources:
                JobAlsoOnSource.objects.get_or_create(job=job, source=src)
        return job

    def update(self, instance, validated_data):
        tag_ids = validated_data.pop("tag_ids", None)
        also_on_ids = validated_data.pop("also_on_source_ids", None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        if tag_ids is not None:
            JobTag.objects.filter(job=instance).delete()
            tags = Tag.objects.filter(pk__in=tag_ids)
            for tag in tags:
                JobTag.objects.get_or_create(job=instance, tag=tag)
        if also_on_ids is not None:
            from apps.jobs.models import JobAlsoOnSource
            JobAlsoOnSource.objects.filter(job=instance).delete()
            sources = Source.objects.filter(pk__in=also_on_ids)
            for src in sources:
                JobAlsoOnSource.objects.get_or_create(job=instance, source=src)
        return instance


class TrackerCardSerializer(serializers.Serializer):
    """FT-05 board card (read only)."""

    id = serializers.IntegerField()
    stage = serializers.CharField()
    notes = serializers.CharField()
    reminder_at = serializers.DateTimeField()
    stage_changed_at = serializers.DateTimeField()
    # Spec 14 E3: which CV went with it and how the candidate found the job (the candidate's own record).
    resume = serializers.SerializerMethodField()
    cv_label = serializers.CharField()
    source = serializers.CharField()
    job = serializers.SerializerMethodField()

    def get_resume(self, obj):
        return str(obj.resume.uuid) if obj.resume_id else None

    def get_job(self, obj):
        return {"slug": obj.job.slug, "title": obj.job.title, "company_name": obj.job.company.name}


class TrackerCardUpdateSerializer(serializers.Serializer):
    stage = serializers.ChoiceField(choices=["saved", "opened", "applied", "interview", "offer", "closed"], required=False)
    notes = serializers.CharField(max_length=2000, allow_blank=True, required=False)
    reminder_at = serializers.DateTimeField(allow_null=True, required=False)
    resume = serializers.UUIDField(allow_null=True, required=False)
    source = serializers.ChoiceField(choices=["", "search", "daily_picks", "daily_plan", "recommendation", "saved",
                                              "company", "other"], allow_blank=True, required=False)

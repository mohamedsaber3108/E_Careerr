"""
Employer Portal Serializers
Phase 3A: Employer self-service portal
"""
from rest_framework import serializers
from django.contrib.auth import get_user_model
from .models import EmployerProfile, EmployerTeamMember, JobPosting, JobApplication, KnockoutQuestion, CandidateRanking, TalentDiscovery, TalentPool, TalentPoolCandidate
from apps.jobs.serializers import CompanySerializer
from apps.jobs.models import Company

User = get_user_model()


class CompanyManageSerializer(serializers.ModelSerializer):
    """Editable company profile for the company's own employers/owners.

    Scoped to the branding/identity fields an employer should control. Slug,
    verification and activation are NOT editable here (slug is identity;
    is_verified is an admin decision; is_active is an admin/ops lever).
    """

    class Meta:
        model = Company
        fields = [
            "id", "uuid", "name", "slug", "org_type", "logo_url", "snippet", "about",
            "description", "industry", "website", "domain", "size",
            "headquarters", "linkedin_url", "careers_page_url", "github_org",
            "is_verified", "is_active", "created_at",
        ]
        read_only_fields = [
            "id", "uuid", "slug", "is_verified", "is_active", "created_at",
        ]


class EmployerProfileSerializer(serializers.ModelSerializer):
    """Serializer for employer profile"""
    company = CompanySerializer(read_only=True)
    user_email = serializers.EmailField(source='user.email', read_only=True)
    user_name = serializers.CharField(source='user.get_full_name', read_only=True)
    
    class Meta:
        model = EmployerProfile
        fields = [
            'id', 'user_email', 'user_name', 'company',
            'job_title', 'phone', 'is_verified', 'verified_at',
            'verification_requested_at', 'verification_note',
            'created_at'
        ]
        read_only_fields = [
            'id', 'is_verified', 'verified_at', 'verification_requested_at',
            'created_at',
        ]


class EmployerProfileWriteSerializer(serializers.ModelSerializer):
    """Serializer for creating/updating employer profile"""
    
    class Meta:
        model = EmployerProfile
        fields = ['company', 'job_title', 'phone']
    
    def validate_company(self, value):
        """Ensure company exists and is active"""
        if not value.is_active:
            raise serializers.ValidationError("This company is not active.")
        return value

    def update(self, instance, validated_data):
        """The company is fixed once the profile exists; moving to another company would hand over its data."""
        validated_data.pop('company', None)
        return super().update(instance, validated_data)


class JobPostingListSerializer(serializers.ModelSerializer):
    """Serializer for listing job postings"""
    company_name = serializers.CharField(source='company.name', read_only=True)
    company_logo = serializers.CharField(source='company.logo_url', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    employment_type_display = serializers.CharField(source='get_employment_type_display', read_only=True)
    remote_type_display = serializers.CharField(source='get_remote_type_display', read_only=True)
    salary_display = serializers.SerializerMethodField()
    applications_count = serializers.SerializerMethodField()
    apply_method = serializers.SerializerMethodField()
    apply_url_status = serializers.SerializerMethodField()

    def get_apply_method(self, obj):
        from .apply_method import method_of
        return method_of(obj.apply_url)

    def get_apply_url_status(self, obj):
        """quick: nothing to check. external: pending until the background check ran, then verified or failed."""
        if not (obj.apply_url or '').strip():
            return 'not_needed'
        if obj.apply_url_checked_at is None:
            return 'pending'
        return 'verified' if obj.apply_url_verified else 'failed'

    # Additive (employer dashboard): applicants of this posting per stage.
    applications_by_stage = serializers.SerializerMethodField()
    
    class Meta:
        model = JobPosting
        fields = [
            'id', 'uuid', 'title', 'company_name', 'company_logo', 'apply_method', 'apply_url_status',
            'location', 'employment_type', 'employment_type_display',
            'remote_type', 'remote_type_display', 'experience_level',
            'salary_min', 'salary_max', 'salary_currency', 'salary_display',
            'status', 'status_display', 'published_at', 'expires_at',
            'views_count', 'clicks_count', 'applications_count', 'applications_by_stage',
            'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'uuid', 'status', 'published_at', 'views_count',
            'clicks_count', 'created_at', 'updated_at'
        ]
    
    def get_salary_display(self, obj):
        """Format salary for display"""
        if not obj.salary_min and not obj.salary_max:
            return None
        
        currency = obj.salary_currency or 'EGP'
        
        if obj.salary_min and obj.salary_max:
            return f"{currency} {obj.salary_min:,} - {obj.salary_max:,}"
        elif obj.salary_min:
            return f"{currency} {obj.salary_min:,}+"
        elif obj.salary_max:
            return f"Up to {currency} {obj.salary_max:,}"
        return None
    
    @staticmethod
    def _applications(obj):
        """Applications live on the mirrored public Job (JobApplication.job), not on the posting itself."""
        from .models import JobApplication

        if not obj.mirrored_job_id:
            return JobApplication.objects.none()
        return JobApplication.objects.filter(job_id=obj.mirrored_job_id)

    def get_applications_count(self, obj):
        """Get count of applications"""
        return self._applications(obj).count()

    def get_applications_by_stage(self, obj):
        from django.db.models import Count

        counts = {row["status"]: row["n"] for row in self._applications(obj).values("status").annotate(n=Count("pk"))}
        return {stage: counts.get(stage, 0) for stage in ("applied", "viewed", "shortlisted", "rejected")}


class JobPostingDetailSerializer(JobPostingListSerializer):
    """Detailed serializer for job posting"""
    company = CompanySerializer(read_only=True)
    employer = EmployerProfileSerializer(read_only=True)

    class Meta(JobPostingListSerializer.Meta):
        fields = JobPostingListSerializer.Meta.fields + [
            'company', 'employer', 'description', 'requirements',
            'apply_url', 'apply_url_verified', 'rejected_reason',
            'custom_form_fields'
        ]
        # Moderation results are set by the platform, never by the poster.
        read_only_fields = list(getattr(JobPostingListSerializer.Meta, 'read_only_fields', [])) + [
            'apply_url_verified', 'rejected_reason',
        ]


class JobPostingWriteSerializer(serializers.ModelSerializer):
    """Serializer for creating/updating job postings.

    `apply_method` is "quick" (apply on E-Career, no URL) or "external" (the employer's own page, checked later in the
    background). If it is left out, a given URL means "external" and no URL means "quick".
    """
    apply_method = serializers.ChoiceField(choices=["quick", "external"], required=False)
    apply_url = serializers.URLField(max_length=2000, required=False, allow_blank=True)

    class Meta:
        model = JobPosting
        fields = [
            'id', 'uuid', 'title', 'description', 'requirements',
            'employment_type', 'experience_level', 'remote_type', 'location',
            'salary_min', 'salary_max', 'salary_currency',
            'apply_url', 'apply_method', 'custom_form_fields'
        ]
        read_only_fields = ['id', 'uuid']
        extra_kwargs = {
            'salary_min': {'min_value': 0, 'max_value': 10**9},
            'salary_max': {'min_value': 0, 'max_value': 10**9},
        }

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['apply_method'] = JobPostingListSerializer.get_apply_method(None, instance)
        data['apply_url_status'] = JobPostingListSerializer.get_apply_url_status(None, instance)
        return data

    def validate(self, data):
        """Apply method rules, and the salary range."""
        from .apply_method import EXTERNAL, QUICK, check_external_apply_url, message_for, method_of

        if data.get('salary_min') and data.get('salary_max'):
            if data['salary_min'] > data['salary_max']:
                raise serializers.ValidationError({
                    'salary_min': 'Minimum salary cannot exceed maximum salary'
                })

        instance = self.instance
        url = data.get('apply_url', instance.apply_url if instance else '')
        method = data.get('apply_method') or (method_of(url) if ('apply_url' in data or instance is None) else method_of(instance.apply_url))
        if method == QUICK:
            data['apply_url'] = ''  # quick apply takes applications on E-Career: no external URL is kept
        else:
            from .permissions import acting_employer_profile

            company = acting_employer_profile(self.context['request'].user).company
            code = check_external_apply_url(url, company)
            if code:
                raise serializers.ValidationError({'apply_url': [message_for(code)]})
            data['apply_url'] = url.strip()
        data.pop('apply_method', None)
        return data


class JobApplicationSerializer(serializers.ModelSerializer):
    """Serializer for job applications (employer view)"""
    user_name = serializers.CharField(source='user.get_full_name', read_only=True)
    user_email = serializers.EmailField(source='user.email', read_only=True)
    job_title = serializers.CharField(source='job.title', read_only=True)
    job_id = serializers.IntegerField(source='job.id', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    cv_url = serializers.SerializerMethodField()

    class Meta:
        model = JobApplication
        fields = [
            'id', 'user_name', 'user_email', 'job_title', 'job_id',
            'status', 'status_display', 'cv_url',
            'custom_form_responses', 'applied_at'
        ]
        read_only_fields = ['id', 'applied_at', 'custom_form_responses']
    
    def get_cv_url(self, obj):
        """Authenticated, authorization-checked download URL (directive
        item 16) — points at JobApplicationViewSet.download_cv rather than
        the bare, predictable, unauthenticated media path
        (obj.cv_snapshot.url). The old value would let anyone who obtained
        the URL (shared, cached, logged) fetch the file with zero auth
        check, forever; this endpoint re-checks that the requester is the
        owning employer on every single request."""
        if obj.cv_snapshot:
            request = self.context.get('request')
            if request:
                return request.build_absolute_uri(f"/api/v1/employer/applications/{obj.id}/cv/")
        return None


class JobApplicationDetailSerializer(JobApplicationSerializer):
    """Detailed serializer for job application"""
    
    # User profile info (for employer to review)
    user_phone = serializers.SerializerMethodField()
    user_profile = serializers.SerializerMethodField()
    
    class Meta(JobApplicationSerializer.Meta):
        fields = JobApplicationSerializer.Meta.fields + [
            'user_phone', 'user_profile'
        ]
    
    def get_user_phone(self, obj):
        """Get user phone if available"""
        try:
            return obj.user.userprofile.phone
        except Exception:
            return None
    
    def get_user_profile(self, obj):
        """Get user profile summary"""
        try:
            profile = obj.user.userprofile
            return {
                'current_position': profile.current_position,
                'years_of_experience': profile.years_of_experience,
                'location': profile.location,
                'skills': profile.skills[:10] if profile.skills else [],
            }
        except Exception:
            return None


class EmployerRegistrationSerializer(serializers.Serializer):
    """Serializer for employer registration"""
    company_id = serializers.IntegerField()
    job_title = serializers.CharField(max_length=100)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True)
    
    def validate_company_id(self, value):
        """Ensure company exists and is active"""
        from apps.jobs.models import Company
        try:
            company = Company.objects.get(id=value, is_active=True)
            return value
        except Company.DoesNotExist:
            raise serializers.ValidationError("Invalid or inactive company.")
    
    def validate(self, data):
        """Check if user already has employer profile"""
        user = self.context['request'].user
        if hasattr(user, 'employer_profile'):
            raise serializers.ValidationError(
                "You already have an employer profile."
            )
        return data


# ============================================================================
# Employer Intelligence Serializers (Phase 4)
# ============================================================================


class KnockoutQuestionSerializer(serializers.ModelSerializer):
    """Serializer for KnockoutQuestion model."""
    
    employer_name = serializers.CharField(source='employer.company.name', read_only=True)
    
    class Meta:
        model = KnockoutQuestion
        fields = [
            'id',
            'employer',
            'employer_name',
            'question_text',
            'question_type',
            'required_answer',
            'pass_if_matches',
            'weight',
            'is_active',
            'created_at',
        ]
        read_only_fields = ['id', 'created_at', 'employer_name']


class KnockoutQuestionCreateSerializer(serializers.ModelSerializer):
    """Serializer for creating/updating KnockoutQuestion."""
    
    class Meta:
        model = KnockoutQuestion
        fields = [
            'question_text',
            'question_type',
            'required_answer',
            'pass_if_matches',
            'weight',
            'is_active',
        ]


class CandidateRankingSerializer(serializers.ModelSerializer):
    """Serializer for CandidateRanking model."""
    
    user_name = serializers.CharField(source='user.get_full_name', read_only=True)
    user_email = serializers.EmailField(source='user.email', read_only=True)
    job_title = serializers.CharField(source='job.title', read_only=True)
    employer_name = serializers.CharField(source='employer.company.name', read_only=True)
    
    class Meta:
        model = CandidateRanking
        fields = [
            'id',
            'job',
            'job_title',
            'employer',
            'employer_name',
            'user',
            'user_name',
            'user_email',
            'overall_score',
            'skill_match_score',
            'experience_score',
            'education_score',
            'salary_expectation_score',
            'knockout_passed',
            'knockout_failures',
            'explanations',
            'status',
            'ranked_at',
        ]
        # The ranking row belongs to the employer that ran it and is about one candidate and one job; only
        # CandidateRankingUpdateSerializer may change the review status.
        read_only_fields = ['id', 'ranked_at', 'user_name', 'user_email', 'employer', 'user', 'job', 'status']


class CandidateRankingUpdateSerializer(serializers.ModelSerializer):
    """Serializer for updating CandidateRanking status."""
    
    class Meta:
        model = CandidateRanking
        fields = ['status']


class TalentDiscoverySerializer(serializers.ModelSerializer):
    """Serializer for TalentDiscovery model."""
    
    user_name = serializers.CharField(source='user.get_full_name', read_only=True)
    user_email = serializers.EmailField(source='user.email', read_only=True)
    employer_name = serializers.CharField(source='employer.company.name', read_only=True)
    
    class Meta:
        model = TalentDiscovery
        fields = [
            'id',
            'employer',
            'employer_name',
            'user',
            'user_name',
            'user_email',
            'source',
            'search_query',
            'matched_skills',
            'viewed_at',
            'saved',
            'notes',
            'created_at',
        ]
        read_only_fields = ['id', 'created_at', 'user_name', 'user_email', 'employer', 'user']


class TalentDiscoveryCreateSerializer(serializers.ModelSerializer):
    """Serializer for creating TalentDiscovery."""
    
    class Meta:
        model = TalentDiscovery
        fields = [
            'user',
            'source',
            'search_query',
            'matched_skills',
            'saved',
            'notes',
        ]


class EmployerRankingRequestSerializer(serializers.Serializer):
    """Serializer for ranking candidates for a job."""
    
    job_id = serializers.IntegerField(required=True)
    candidate_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        default=list,
        max_length=100,  # one ranking request names at most 100 candidates
    )
    rank_all = serializers.BooleanField(
        default=False,
        help_text="Rank all candidates for this job"
    )


class EmployerRankingResponseSerializer(serializers.Serializer):
    """Serializer for ranking response."""

    job_id = serializers.IntegerField()
    candidates_ranked = serializers.IntegerField()
    rankings = serializers.ListField(
        child=serializers.DictField()
    )


# ============================================================================
# Talent Pool Serializers
# ============================================================================


class TalentPoolCandidateSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source='user.get_full_name', read_only=True)
    user_email = serializers.EmailField(source='user.email', read_only=True)

    class Meta:
        model = TalentPoolCandidate
        fields = [
            'id', 'user', 'user_name', 'user_email',
            'tags', 'notes', 'rating', 'source', 'added_at',
        ]
        read_only_fields = ['id', 'added_at', 'user_name', 'user_email']


class TalentPoolSerializer(serializers.ModelSerializer):
    # Reads the model's `candidate_count` @property directly (raw member
    # count, not discoverability-filtered — see TalentPool.candidate_count
    # vs TalentPool.active_candidates()). No queryset annotation needed/used.
    candidate_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = TalentPool
        fields = [
            'id', 'name', 'description', 'is_active',
            'candidate_count', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'candidate_count', 'created_at', 'updated_at']


class TalentPoolDetailSerializer(serializers.ModelSerializer):
    # Privacy: only candidates who are STILL opted in to Talent Pool
    # discovery right now are exposed to the employer here — a candidate who
    # withdrew consent after being added must stop appearing, even though
    # the underlying TalentPoolCandidate row (audit record) is retained.
    # See TalentPool.active_candidates().
    candidates = serializers.SerializerMethodField()
    candidate_count = serializers.SerializerMethodField()

    class Meta:
        model = TalentPool
        fields = [
            'id', 'name', 'description', 'is_active',
            'candidate_count', 'candidates', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'candidate_count', 'created_at', 'updated_at']

    def get_candidates(self, obj):
        return TalentPoolCandidateSerializer(obj.active_candidates(), many=True).data

    def get_candidate_count(self, obj):
        return obj.active_candidates().count()


class AddCandidateSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    tags = serializers.ListField(child=serializers.CharField(), required=False, default=list)
    notes = serializers.CharField(required=False, default='')
    source = serializers.ChoiceField(
        choices=['manual', 'search', 'application', 'recommendation'],
        default='manual'
    )


class EmployerTeamMemberSerializer(serializers.ModelSerializer):
    # Null-safe: a pending email invite has no linked user yet.
    user_email = serializers.SerializerMethodField()
    user_name = serializers.SerializerMethodField()
    company_name = serializers.CharField(source='company.name', read_only=True)
    role_display = serializers.CharField(source='get_role_display', read_only=True)
    invited_by_email = serializers.EmailField(source='invited_by.email', read_only=True)
    is_pending = serializers.SerializerMethodField()

    class Meta:
        model = EmployerTeamMember
        fields = [
            'id', 'user_email', 'user_name', 'company_name', 'invite_email',
            'role', 'role_display', 'invited_by_email',
            'invited_at', 'accepted_at', 'is_active', 'is_pending',
        ]
        read_only_fields = ['invited_at', 'accepted_at', 'invite_email']

    def get_user_email(self, obj):
        return obj.user.email if obj.user_id else (obj.invite_email or None)

    def get_user_name(self, obj):
        if obj.user_id:
            return obj.user.get_full_name() or obj.user.email
        return obj.invite_email or None

    def get_is_pending(self, obj):
        # Pending = invited but not yet accepted (or user not yet registered).
        return obj.accepted_at is None


class EmployerTeamInviteSerializer(serializers.Serializer):
    email = serializers.EmailField()
    role = serializers.ChoiceField(
        choices=['admin', 'recruiter', 'hiring_manager', 'viewer'],
    )
    # Note: a non-registered email is allowed — it becomes a pending invite that
    # links to the user when they sign up / accept with that email.

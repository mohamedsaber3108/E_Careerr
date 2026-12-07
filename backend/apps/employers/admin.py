"""
Employer Portal Admin using django-unfold.
Phase 3A: Employer self-service portal
Phase 3C: Admin Dashboard Extensions
"""
from django.contrib import admin
from django.conf import settings
from django.utils import timezone
from django.utils.html import format_html
from django.urls import reverse
from django.contrib import messages
from unfold.admin import ModelAdmin
from unfold.decorators import display
try:
    from unfold.enums import Color
except ImportError:
    class Color:
        GREEN = "green"
        GRAY = "gray"
        RED = "red"
        YELLOW = "yellow"
        BLUE = "blue"
        PURPLE = "purple"

from django.utils.translation import gettext_lazy as _
from unfold.admin import TabularInline
from unfold.contrib.filters.admin import RangeDateTimeFilter

from .models import (
    EmployerProfile, EmployerTeamMember, JobPosting, JobApplication, KnockoutQuestion, CandidateRanking,
    TalentDiscovery, TalentPool, TalentPoolCandidate,
)


@admin.register(EmployerProfile)
class EmployerProfileAdmin(ModelAdmin):
    """
    Admin interface for employer profiles.
    Enhanced with unfold styling.
    """
    
    list_display = [
        'user_email',
        'company',
        'job_title',
        'is_verified',
        'verified_at',
        'created_at'
    ]
    list_filter = ['is_verified', 'company__industry', 'created_at']
    search_fields = ['user__email', 'company__name', 'job_title']
    readonly_fields = ['created_at', 'is_verified', 'verified_at', 'verified_by', 'verification_requested_at',
                       'verification_note', 'verification_rejected_at', 'verification_decision_note']
    list_select_related = ['user', 'company']
    
    fieldsets = (
        ('User & Company', {
            'fields': ('user', 'company', 'job_title', 'phone')
        }),
        ('Verification', {
            'fields': ('is_verified', 'verified_at', 'verified_by', 'verification_requested_at',
                       'verification_note', 'verification_rejected_at', 'verification_decision_note')
        }),
        ('Timestamps', {
            'fields': ('created_at',),
            'classes': ('collapse',)
        }),
    )
    
    actions = ['approve_employers', 'reject_employers', 'revoke_employers']

    @display(description=_('Email'), ordering='user__email')
    def user_email(self, obj):
        return obj.user.email

    @admin.action(description=_("Approve selected employers (with a reason)"), permissions=['change'])
    def approve_employers(self, request, queryset):
        from apps.scraper.admin_pages import action_redirect
        return action_redirect(request, 'verification_approve', queryset.filter(is_verified=False))

    @admin.action(description=_("Reject selected verification requests (with a reason)"), permissions=['change'])
    def reject_employers(self, request, queryset):
        from apps.scraper.admin_pages import action_redirect
        return action_redirect(request, 'verification_reject', queryset.filter(is_verified=False))

    @admin.action(description=_("Revoke verification of selected employers (with a reason)"), permissions=['change'])
    def revoke_employers(self, request, queryset):
        from apps.scraper.admin_pages import action_redirect
        return action_redirect(request, 'verification_revoke', queryset.filter(is_verified=True))


@admin.register(EmployerTeamMember)
class EmployerTeamMemberAdmin(ModelAdmin):
    """Seats of an employer account. Company and candidate permissions never mix: this only edits the company seat."""
    list_display = ['member', 'company', 'role', 'is_active', 'invited_at', 'accepted_at']
    list_filter = ['role', 'is_active', ('invited_at', RangeDateTimeFilter)]
    search_fields = ['user__email', 'invite_email', 'company__name']
    list_select_related = ['user', 'company']
    autocomplete_fields = ['company']
    readonly_fields = ['user', 'invite_email', 'invited_by', 'invited_at', 'accepted_at']

    @display(description=_('Member'))
    def member(self, obj):
        return obj.user.email if obj.user_id else (obj.invite_email or '-')


class TalentPoolCandidateInline(TabularInline):
    """Who is in the pool. Read-only: employer notes stay private to the employer and consent is never edited here."""
    model = TalentPoolCandidate
    extra = 0
    can_delete = False
    fields = ['user', 'source', 'rating', 'was_discoverable_at_creation']
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(TalentPool)
class TalentPoolAdmin(ModelAdmin):
    """Employer talent pools. Staff can only switch a pool off (is_active); content is the employer's."""
    list_display = ['name', 'employer', 'is_active', 'candidate_total', 'created_at']
    list_filter = ['is_active', ('created_at', RangeDateTimeFilter)]
    search_fields = ['name', 'employer__company__name', 'employer__user__email']
    list_select_related = ['employer__company', 'employer__user']
    readonly_fields = ['uuid', 'employer', 'name', 'description', 'created_at', 'updated_at']
    inlines = [TalentPoolCandidateInline]

    @display(description=_('Candidates'))
    def candidate_total(self, obj):
        return obj.candidates.count()

    def has_add_permission(self, request, *args):
        return False


@admin.register(JobPosting)
class JobPostingAdmin(ModelAdmin):
    """
    Admin interface for employer job postings.
    Enhanced with unfold styling.
    """
    
    list_display = [
        'title',
        'employer_company',
        'status_badge',
        'employment_type',
        'location',
        'views_count',
        'clicks_count',
        'created_at'
    ]
    list_filter = ['status', 'employment_type', 'remote_type', 'experience_level', 'created_at']
    search_fields = ['title', 'employer__company__name', 'location']
    readonly_fields = [
        'uuid', 'employer', 'company', 'views_count', 'clicks_count',
        'published_at', 'created_at', 'updated_at', 'mirrored_job',
        # O19-8.2: only the verify action (and the verification engine) may set these.
        'apply_url_verified', 'apply_url_checked_at',
    ]
    
    fieldsets = (
        ('Job Information', {
            'fields': ('title', 'description', 'requirements')
        }),
        ('Employer & Company', {
            'fields': ('employer', 'company', 'mirrored_job')
        }),
        ('Classification', {
            'fields': ('employment_type', 'experience_level', 'remote_type', 'location')
        }),
        ('Salary', {
            'fields': ('salary_min', 'salary_max', 'salary_currency'),
            'classes': ('collapse',)
        }),
        ('Application', {
            'fields': ('apply_url', 'apply_url_verified', 'apply_url_checked_at')
        }),
        ('Status', {
            'fields': ('status', 'published_at', 'expires_at', 'rejected_reason')
        }),
        ('Analytics', {
            'fields': ('views_count', 'clicks_count'),
            'classes': ('collapse',)
        }),
        ('Metadata', {
            'fields': ('uuid', 'created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )
    
    actions = ['approve_jobs', 'reject_jobs', 'verify_apply_urls']
    
    @display(description='Company', ordering='employer__company__name')
    def employer_company(self, obj):
        return obj.employer.company.name
    
    @display(
        description='Status',
        label={
            'published': Color.GREEN,
            'pending_review': Color.YELLOW,
            'rejected': Color.RED,
            'draft': Color.GRAY,
            'expired': Color.GRAY,
        }
    )
    def status_badge(self, obj):
        return obj.get_status_display()
    
    @admin.action(description="Approve and publish selected jobs")
    def approve_jobs(self, request, queryset):
        """Approve and publish selected jobs"""
        from apps.jobs.models import Job
        from apps.core.utils import make_unique_slug
        from apps.core.models import ActivityLog

        approved_count = 0
        for job_post in queryset.filter(status='pending_review'):
            # Create Job from JobPosting
            slug = make_unique_slug(Job, job_post.title)
            site = (getattr(settings, 'FRONTEND_URL', '') or 'https://jobs.usamif.com').rstrip('/')
            job = Job.objects.create(
                title=job_post.title,
                slug=slug,
                company=job_post.company,
                description=job_post.description,
                location=job_post.location,
                location_type=job_post.remote_type,
                experience_level=job_post.experience_level,
                employment_type=job_post.employment_type,
                salary_min=job_post.salary_min,
                salary_max=job_post.salary_max,
                salary_currency=job_post.salary_currency,
                # Quick apply: no external URL; the job page on E-Career is its own source.
                source_url=job_post.apply_url or f"{site}/app/jobs/{slug}",
                direct_apply_url=job_post.apply_url,
                apply_url_verified=bool(job_post.apply_url and job_post.apply_url_verified),
                field_provenance={'apply_method': 'external' if job_post.apply_url else 'quick'},
                source_type='employer_posted',
                status='active',
                quality_state='direct_verified' if (job_post.apply_url_verified or not job_post.apply_url) else 'needs_verification',
                posted_at=timezone.now().date(),
                legitimacy_score=1.0,
            )

            # Link the job posting to the job
            job_post.mirrored_job = job
            job_post.status = 'published'
            job_post.published_at = timezone.now()
            job_post.save()

            ActivityLog.objects.create(
                user=request.user,
                action="approve_job",
                target_type="JobPosting",
                target_id=str(job_post.pk),
                metadata={"title": job_post.title, "job_id": str(job.pk)},
            )
            approved_count += 1

        self.message_user(
            request,
            f'{approved_count} job(s) approved and published.',
            messages.SUCCESS
        )
    
    @admin.action(description="Reject selected job postings")
    def reject_jobs(self, request, queryset):
        """Reject selected job postings"""
        from apps.core.models import ActivityLog
        to_reject = queryset.filter(status='pending_review')
        for job_post in to_reject:
            ActivityLog.objects.create(
                user=request.user,
                action="reject_job",
                target_type="JobPosting",
                target_id=str(job_post.pk),
                metadata={"title": job_post.title},
            )
        count = to_reject.update(status='rejected')
        self.message_user(request, f'{count} job(s) rejected.', messages.WARNING)
    
    @admin.action(description="Verify apply URLs (automated)")
    def verify_apply_urls(self, request, queryset):
        """Run automated domain verification on selected job postings"""
        from apps.core.audit import record
        from .domain_verification import verify_job_posting_url

        verified = 0
        failed = 0
        manual_review = 0

        for job_posting in queryset:
            result = verify_job_posting_url(job_posting)
            record(
                request=request, action="verify_apply_url", target=f"JobPosting:{job_posting.pk}",
                result="allowed" if result['is_valid'] else "denied",
                reason="verified" if result['is_valid'] else ("manual review" if result['requires_manual_review'] else "blocked"),
            )

            if result['is_valid']:
                verified += 1
            elif result['requires_manual_review']:
                manual_review += 1
            else:
                failed += 1

        # Build message
        msg_parts = []
        if verified > 0:
            msg_parts.append(f'{verified} verified')
        if failed > 0:
            msg_parts.append(f'{failed} blocked (aggregators)')
        if manual_review > 0:
            msg_parts.append(f'{manual_review} need manual review')

        self.message_user(
            request,
            f'Domain verification complete: {", ".join(msg_parts)}',
            messages.SUCCESS if failed == 0 else messages.WARNING
        )


@admin.register(JobApplication)
class JobApplicationAdmin(ModelAdmin):
    """
    Admin interface for job applications.
    Enhanced with unfold styling.
    """
    
    list_display = [
        'user_email',
        'job_title',
        'status_badge',
        'applied_at'
    ]
    list_filter = ['status', 'applied_at']
    search_fields = ['user__email', 'job__title']
    readonly_fields = ['user', 'job', 'applied_at', 'cv_snapshot']
    
    fieldsets = (
        ('Application', {
            'fields': ('user', 'job', 'status')
        }),
        ('CV Snapshot', {
            'fields': ('cv_snapshot',)
        }),
        ('Timestamps', {
            'fields': ('applied_at',),
        }),
    )
    
    @display(description='Applicant Email', ordering='user__email')
    def user_email(self, obj):
        return obj.user.email
    
    @display(description='Job', ordering='job__title')
    def job_title(self, obj):
        return obj.job.title
    
    @display(
        description='Status',
        label={
            'pending': Color.YELLOW,
            'reviewed': Color.BLUE,
            'shortlisted': Color.GREEN,
            'rejected': Color.RED,
            'hired': Color.PURPLE,
        }
    )
    def status_badge(self, obj):
        return obj.get_status_display()


def get_pending_verifications_count():
    """Badge count for pending employer verifications"""
    return EmployerProfile.objects.filter(is_verified=False).count()


def get_pending_jobs_count():
    """Badge count for pending job approvals"""
    return JobPosting.objects.filter(status='pending_review').count()


# ============================================================================
# Employer Intelligence Admin (Phase 4)
# ============================================================================


@admin.register(KnockoutQuestion)
class KnockoutQuestionAdmin(ModelAdmin):
    """Admin for KnockoutQuestion model."""
    
    list_display = [
        'question_text',
        'employer_company',
        'question_type',
        'pass_if_matches',
        'weight',
        'is_active',
        'created_at',
    ]
    list_filter = ['question_type', 'pass_if_matches', 'is_active', 'created_at']
    search_fields = ['question_text', 'employer__company__name']
    readonly_fields = ['created_at']
    
    fieldsets = (
        ('Question', {
            'fields': ('question_text', 'question_type', 'required_answer')
        }),
        ('Evaluation', {
            'fields': ('pass_if_matches', 'weight')
        }),
        ('Status', {
            'fields': ('is_active', 'created_at')
        }),
    )
    
    @display(description='Company', ordering='employer__company__name')
    def employer_company(self, obj):
        return obj.employer.company.name


@admin.register(CandidateRanking)
class CandidateRankingAdmin(ModelAdmin):
    """Admin for CandidateRanking model."""
    
    list_display = [
        'user_email',
        'job_title',
        'overall_score',
        'skill_match_score',
        'experience_score',
        'knockout_passed',
        'status',
        'ranked_at',
    ]
    list_filter = ['status', 'knockout_passed', 'ranked_at']
    search_fields = ['user__email', 'job__title']
    readonly_fields = ['ranked_at']
    
    fieldsets = (
        ('Candidate & Job', {
            'fields': ('user', 'job', 'employer')
        }),
        ('Scores', {
            'fields': (
                'overall_score', 'skill_match_score', 'experience_score',
                'education_score', 'salary_expectation_score'
            )
        }),
        ('Knockout Evaluation', {
            'fields': ('knockout_passed', 'knockout_failures')
        }),
        ('Explanations', {
            'fields': ('explanations',),
            'classes': ('collapse',)
        }),
        ('Status', {
            'fields': ('status', 'ranked_at')
        }),
    )
    
    @display(description='Applicant Email', ordering='user__email')
    def user_email(self, obj):
        return obj.user.email
    
    @display(description='Job', ordering='job__title')
    def job_title(self, obj):
        return obj.job.title


@admin.register(TalentDiscovery)
class TalentDiscoveryAdmin(ModelAdmin):
    """Admin for TalentDiscovery model."""
    
    list_display = [
        'user_email',
        'employer_company',
        'source',
        'search_query',
        'matched_skills_count',
        'viewed_at',
        'saved',
        'created_at',
    ]
    list_filter = ['source', 'saved', 'created_at']
    search_fields = ['user__email', 'search_query', 'employer__company__name']
    readonly_fields = ['created_at']
    
    fieldsets = (
        ('Discovery', {
            'fields': ('user', 'employer', 'source')
        }),
        ('Search Context', {
            'fields': ('search_query', 'matched_skills')
        }),
        ('Interaction', {
            'fields': ('viewed_at', 'saved', 'notes')
        }),
        ('Timestamps', {
            'fields': ('created_at',),
        }),
    )
    
    @display(description='Applicant Email', ordering='user__email')
    def user_email(self, obj):
        return obj.user.email
    
    @display(description='Company', ordering='employer__company__name')
    def employer_company(self, obj):
        return obj.employer.company.name
    
    @display(description='Matched Skills')
    def matched_skills_count(self, obj):
        return len(obj.matched_skills) if obj.matched_skills else 0

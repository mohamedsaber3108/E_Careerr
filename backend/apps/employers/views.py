"""
Employer Portal Views
Phase 3A: Employer self-service portal
"""
import logging

from rest_framework import viewsets, status, generics
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from apps.core.flags import FeatureEnabled
from apps.payments import entitlements
from apps.payments.entitlements import RequiresFeature, RequiresMinLevel
from django.utils import timezone
from django.shortcuts import get_object_or_404
from django.db.models import Count, Sum, Q

_log = logging.getLogger(__name__)
_INTERNAL_ERROR = "Something went wrong. Please try again."

from .models import EmployerProfile, EmployerTeamMember, JobPosting, JobApplication, KnockoutQuestion, CandidateRanking, TalentDiscovery, TalentPool, TalentPoolCandidate
from .serializers import (
    EmployerProfileSerializer,
    EmployerProfileWriteSerializer,
    JobPostingListSerializer,
    JobPostingDetailSerializer,
    JobPostingWriteSerializer,
    JobApplicationSerializer,
    JobApplicationDetailSerializer,
    EmployerRegistrationSerializer,
    KnockoutQuestionSerializer,
    KnockoutQuestionCreateSerializer,
    CandidateRankingSerializer,
    CandidateRankingUpdateSerializer,
    TalentDiscoverySerializer,
    TalentDiscoveryCreateSerializer,
    EmployerRankingRequestSerializer,
    EmployerRankingResponseSerializer,
    TalentPoolSerializer,
    TalentPoolDetailSerializer,
    TalentPoolCandidateSerializer,
    AddCandidateSerializer,
    EmployerTeamMemberSerializer,
    EmployerTeamInviteSerializer,
)
from .permissions import (
    acting_employer_profile,
    IsEmployer,
    IsVerifiedEmployer,
    IsOwnerEmployer,
    CanPostJobs,
    CanViewApplicants,
)
from apps.events.emitter import emit
from apps.events.types import (
    EMPLOYER_JOB_POSTED,
    EMPLOYER_JOB_UPDATED,
    EMPLOYER_JOB_CLOSED,
    EMPLOYER_CANDIDATE_VIEWED,
    EMPLOYER_CANDIDATE_SHORTLISTED,
    EMPLOYER_VERIFICATION_REQUESTED,
    EMPLOYER_TEAM_INVITED,
    EMPLOYER_TEAM_JOINED,
    USER_PROFILE_UPDATED,
)


class EmployerRegistrationView(generics.CreateAPIView):
    """
    Register as an employer.
    POST /api/v1/employer/register/
    """
    serializer_class = EmployerRegistrationSerializer
    permission_classes = [IsAuthenticated, FeatureEnabled("employer_branding")]
    
    def perform_create(self, serializer):
        from apps.jobs.models import Company

        company = Company.objects.get(id=serializer.validated_data['company_id'])

        employer = EmployerProfile.objects.create(
            user=self.request.user,
            company=company,
            job_title=serializer.validated_data.get('job_title', ''),
            phone=serializer.validated_data.get('phone', ''),
        )

        self.request.user.role = 'employer'
        self.request.user.save(update_fields=['role'])

        return employer
    
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        # Check if user already has employer profile
        if hasattr(request.user, 'employer_profile'):
            return Response(
                {'error': 'You already have an employer profile.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        employer = self.perform_create(serializer)
        
        return Response(
            {
                'message': 'Employer profile created. Awaiting verification.',
                'employer': EmployerProfileSerializer(employer).data
            },
            status=status.HTTP_201_CREATED
        )


# Profile actions gated by a plan level (inert while entitlements_enforced is OFF).
_PROFILE_ACTION_LEVELS = {
    "analytics": ("analytics", "basic"),
    "company": ("employer_branding", "basic"),
}


class EmployerProfileViewSet(viewsets.ModelViewSet):
    """
    Employer profile management.
    
    GET /api/v1/employer/profile/ - Get employer profile
    PUT /api/v1/employer/profile/ - Update profile
    POST /api/v1/employer/profile/request_verification/ - Request verification
    """
    permission_classes = [IsAuthenticated, IsEmployer]

    def get_permissions(self):
        # Real bug found during the 2026-09-21 browser-E2E acceptance
        # pass: a brand-new employer-role user who has signed up but not
        # yet completed onboarding has no EmployerProfile AND no team
        # membership, so IsEmployer.has_permission() returns False and
        # DRF short-circuits with a 403 BEFORE list()'s own "no profile
        # yet -> 404" handling ever runs. The frontend only knows how to
        # treat a 404 as "redirect to /app/employer/register" (confirmed
        # in EmployerDashboard.tsx/CompanySettings.tsx/etc.), so this 403
        # was an opaque "couldn't load your dashboard" error for every
        # first-time employer instead of the intended onboarding redirect.
        # Fix: `list` (the "read my own profile" action the frontend
        # actually calls) only requires IsAuthenticated here; it still
        # correctly scopes to request.user and returns a real 404 when no
        # profile exists — IsEmployer continues gating every other action
        # (create/update/request_verification etc.), which do need a real
        # employer role/profile already in place.
        if self.action == "list":
            return [IsAuthenticated(), FeatureEnabled("employer_branding")()]
        perms = [IsAuthenticated(), IsEmployer(), FeatureEnabled("employer_branding")()]
        if self.action in _PROFILE_ACTION_LEVELS:
            perms.append(RequiresMinLevel(*_PROFILE_ACTION_LEVELS[self.action])())
        return perms

    def get_queryset(self):
        return EmployerProfile.objects.filter(user=self.request.user)
    
    def get_serializer_class(self):
        if self.action in ['create', 'update', 'partial_update']:
            return EmployerProfileWriteSerializer
        return EmployerProfileSerializer
    
    def get_object(self):
        """Always return the current user's employer profile"""
        return self.request.user.employer_profile
    
    def list(self, request):
        """Return the current user's employer profile"""
        try:
            profile = request.user.employer_profile
            serializer = EmployerProfileSerializer(profile)
            return Response(serializer.data)
        except EmployerProfile.DoesNotExist:
            return Response(
                {'error': 'Employer profile not found'},
                status=status.HTTP_404_NOT_FOUND
            )
    
    @action(detail=False, methods=['post'])
    def request_verification(self, request):
        """Request employer verification.

        Persists the request (timestamp + optional note) so admins have a real
        queue to act on and the employer can see it was received, and emits an
        event so the admin/notification layer is informed. Admin approval still
        happens via the admin surface (sets is_verified + verified_at/by).
        """
        try:
            employer = request.user.employer_profile
        except EmployerProfile.DoesNotExist:
            return Response(
                {'error': 'Employer profile not found'},
                status=status.HTTP_404_NOT_FOUND
            )

        if employer.is_verified:
            return Response(
                {'error': 'Already verified'},
                status=status.HTTP_400_BAD_REQUEST
            )

        note = (request.data.get('note') or '').strip()[:2000]
        employer.verification_requested_at = timezone.now()
        if note:
            employer.verification_note = note
        employer.save(update_fields=['verification_requested_at', 'verification_note'])

        emit(
            event_type=EMPLOYER_VERIFICATION_REQUESTED,
            category='employer',
            user=request.user,
            target_type='company',
            target_id=str(employer.company_id),
            data={'company': employer.company.name, 'note': note},
            request=request,
        )

        return Response({
            'message': 'Verification request submitted. An admin will review your profile.',
            'status': 'pending',
            'requested_at': employer.verification_requested_at.isoformat(),
        })
    
    @action(detail=False, methods=['get'])
    def stats(self, request):
        """Get employer statistics"""
        try:
            employer = request.user.employer_profile
        except EmployerProfile.DoesNotExist:
            return Response(
                {'error': 'Employer profile not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        # Get job posting stats
        job_stats = JobPosting.objects.filter(employer=employer).aggregate(
            total_jobs=Count('id'),
            active_jobs=Count('id', filter=Q(status='published')),
            draft_jobs=Count('id', filter=Q(status='draft')),
            pending_jobs=Count('id', filter=Q(status='pending_review')),
        )
        
        # Get application stats
        from datetime import timedelta

        application_stats = JobApplication.objects.filter(
            job__employer_posting__employer=employer
        ).aggregate(
            total_applications=Count('id'),
            new_applications=Count('id', filter=Q(status='applied')),
            viewed_applications=Count('id', filter=Q(status='viewed')),
            shortlisted=Count('id', filter=Q(status='shortlisted')),
            rejected=Count('id', filter=Q(status='rejected')),
            # Additive (employer dashboard): applications received in the last 7 days.
            new_last_7_days=Count('id', filter=Q(applied_at__gte=timezone.now() - timedelta(days=7))),
        )
        
        # Get total views and clicks
        engagement_stats = JobPosting.objects.filter(
            employer=employer
        ).aggregate(
            total_views=Sum('views_count'),
            total_clicks=Sum('clicks_count'),
        )
        
        return Response({
            'jobs': job_stats,
            'applications': application_stats,
            'engagement': engagement_stats,
            'is_verified': employer.is_verified,
        })

    @action(detail=False, methods=['get', 'patch'])
    def company(self, request):
        """Get or edit the caller's company profile.

        GET: any employer/active team member on the company can read it.
        PATCH: only the company owner or an admin team member may edit it
        (frontend permission is NOT trusted — this is enforced server-side).
        """
        from .serializers import CompanyManageSerializer

        company, member_role = _resolve_company_and_role(request.user)
        if company is None:
            return Response(
                {'error': 'No company is associated with your account.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        if request.method == 'GET':
            return Response(CompanyManageSerializer(company).data)

        # PATCH — owner/admin only.
        if member_role not in ('owner', 'admin'):
            return Response(
                {'error': 'Only a company owner or admin can edit the company profile.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = CompanyManageSerializer(company, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        emit(
            event_type=USER_PROFILE_UPDATED,
            category='employer',
            user=request.user,
            target_type='company',
            target_id=str(company.id),
            data={'company': company.name, 'fields': list(request.data.keys())},
            request=request,
        )
        return Response(CompanyManageSerializer(company).data)

    @action(detail=False, methods=['get'])
    def billing(self, request):
        """Employer-scoped billing snapshot: the company's active plan, seat
        usage, and entitlement limits — all from real data. No fabricated
        numbers; seat usage is a live count of active team members.
        """
        from apps.core.models import CompanySubscription

        company, role = _resolve_company_and_role(request.user)
        if company is None:
            return Response(
                {'error': 'No company is associated with your account.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        from apps.payments.billing_access import BILLING_ROLES

        if role not in BILLING_ROLES:  # plan, usage and invoices are for the company's billing roles only
            return Response({'error': 'Only a company owner or admin can see billing.'},
                            status=status.HTTP_403_FORBIDDEN)

        sub = (CompanySubscription.objects
               .filter(company=company, status__in=('active', 'trial'))
               .select_related('plan').first())

        active_seats = EmployerTeamMember.objects.filter(
            company=company, is_active=True,
        ).count()
        active_jobs = JobPosting.objects.filter(
            company=company, status__in=('draft', 'published', 'pending_review'),
        ).count()

        plan_data = None
        if sub:
            p = sub.plan
            plan_data = {
                'name': p.name,
                'status': sub.status,
                'started_at': sub.started_at,
                'seat_limit': p.seat_limit,
                'job_posting_limit': p.job_posting_limit,
                'candidate_search_limit': p.candidate_search_limit,
                'ai_features_enabled': p.ai_features_enabled,
                'feature_flags': p.feature_flags,
            }

        def _remaining(limit, used):
            # 0 limit = unlimited; otherwise remaining never goes below 0.
            return None if not limit else max(0, limit - used)

        return Response({
            'company': {
                'id': company.id, 'name': company.name,
                'org_type': company.org_type, 'is_verified': company.is_verified,
            },
            'plan': plan_data,
            'has_subscription': bool(sub),
            'usage': {
                'seats_used': active_seats,
                'seats_limit': plan_data['seat_limit'] if plan_data else 0,
                'seats_remaining': _remaining(plan_data['seat_limit'] if plan_data else 0, active_seats),
                'active_jobs': active_jobs,
                'jobs_limit': plan_data['job_posting_limit'] if plan_data else 0,
                'jobs_remaining': _remaining(plan_data['job_posting_limit'] if plan_data else 0, active_jobs),
            },
        })

    @action(detail=False, methods=['get'])
    def analytics(self, request):
        """Real hiring analytics for the employer's company.

        Every number is a DB aggregate over this employer's JobPosting /
        JobApplication rows — no fabricated series. Returns:
          - funnel: applied -> viewed -> shortlisted -> rejected counts
          - applications_over_time: daily counts for the last N days (default 30)
          - top_jobs: per-posting views/clicks/applications (top by applications)
          - totals: headline counts
        """
        from datetime import timedelta
        from django.db.models.functions import TruncDate

        try:
            employer = request.user.employer_profile
        except EmployerProfile.DoesNotExist:
            # A team member without their own profile still belongs to a company.
            company, _role = _resolve_company_and_role(request.user)
            if company is None:
                return Response({'error': 'No company found.'}, status=status.HTTP_404_NOT_FOUND)
            postings = JobPosting.objects.filter(company=company)
        else:
            postings = JobPosting.objects.filter(employer=employer)

        try:
            days = max(1, min(365, int(request.query_params.get('days', 30))))
        except (TypeError, ValueError):
            days = 30
        since = timezone.now() - timedelta(days=days)

        applications = JobApplication.objects.filter(job__employer_posting__in=postings)

        # Funnel — counts by status (real).
        funnel = applications.aggregate(
            applied=Count('id', filter=Q(status='applied')),
            viewed=Count('id', filter=Q(status='viewed')),
            shortlisted=Count('id', filter=Q(status='shortlisted')),
            rejected=Count('id', filter=Q(status='rejected')),
        )
        funnel['total'] = applications.count()

        # Applications over time — daily buckets over the window, zero-filled so
        # the chart has a continuous axis (zero-fill is honest: 0 real apps).
        raw = (applications.filter(applied_at__gte=since)
               .annotate(day=TruncDate('applied_at'))
               .values('day').annotate(count=Count('id')).order_by('day'))
        by_day = {row['day'].isoformat(): row['count'] for row in raw if row['day']}
        series = []
        start_date = since.date()
        for i in range(days + 1):
            d = (start_date + timedelta(days=i)).isoformat()
            series.append({'date': d, 'count': by_day.get(d, 0)})

        # Per-job performance (real views/clicks + live application counts).
        top_jobs = []
        for jp in postings.order_by('-views_count')[:50]:
            app_count = JobApplication.objects.filter(job__employer_posting=jp).count()
            top_jobs.append({
                'id': jp.id,
                'title': jp.title,
                'status': jp.status,
                'views': jp.views_count,
                'clicks': jp.clicks_count,
                'applications': app_count,
            })
        top_jobs.sort(key=lambda j: j['applications'], reverse=True)

        return Response({
            'window_days': days,
            'totals': {
                'jobs': postings.count(),
                'published_jobs': postings.filter(status='published').count(),
                'applications': funnel['total'],
                'views': postings.aggregate(v=Sum('views_count'))['v'] or 0,
                'clicks': postings.aggregate(c=Sum('clicks_count'))['c'] or 0,
            },
            'funnel': funnel,
            'applications_over_time': series,
            'top_jobs': top_jobs[:10],
        })


def _resolve_company_and_role(user):
    """Resolve (company, role) for an employer user.

    Prefers an owner EmployerProfile; otherwise falls back to an active,
    accepted team membership. Returns (None, None) if neither exists. The role
    is the team-membership role when available (authoritative for management),
    else 'owner' for the profile owner.
    """
    from .permissions import _get_team_membership

    membership = _get_team_membership(user)
    if membership:
        return membership.company, membership.role
    profile = getattr(user, 'employer_profile', None)
    if profile is not None:
        from .models import EmployerTeamMember

        # A profile with no team row at all is the company owner. A user who has team rows but no active
        # accepted one was removed or never accepted, and a leftover profile must not give them the owner role.
        if not EmployerTeamMember.objects.filter(user=user).exists():
            return profile.company, 'owner'
    return None, None


class JobPostingViewSet(viewsets.ModelViewSet):
    """
    Employer job posting management.
    
    GET /api/v1/employer/jobs/ - List employer's jobs
    POST /api/v1/employer/jobs/ - Create job post
    GET /api/v1/employer/jobs/{id}/ - Get job detail
    PUT /api/v1/employer/jobs/{id}/ - Update job
    DELETE /api/v1/employer/jobs/{id}/ - Delete job
    POST /api/v1/employer/jobs/{id}/publish/ - Submit for review
    POST /api/v1/employer/jobs/{id}/close/ - Close job
    GET /api/v1/employer/jobs/{id}/applicants/ - Get applicants
    """
    permission_classes = [IsAuthenticated, IsVerifiedEmployer]

    # Write actions additionally require the finer-grained CanPostJobs role
    # (owner/admin/recruiter) — a hiring_manager/viewer can read but not create
    # or mutate postings. Reads stay at IsVerifiedEmployer.
    _WRITE_ACTIONS = {'create', 'update', 'partial_update', 'destroy', 'publish', 'close', 'reopen'}

    def get_permissions(self):
        if getattr(self, 'action', None) in self._WRITE_ACTIONS:
            return [IsAuthenticated(), IsVerifiedEmployer(), CanPostJobs(), FeatureEnabled("job_posts_active")()]
        return [IsAuthenticated(), IsVerifiedEmployer(), FeatureEnabled("job_posts_active")()]

    def get_queryset(self):
        return JobPosting.objects.filter(
            employer=acting_employer_profile(self.request.user)
        ).select_related('company', 'employer', 'employer__user')
    
    def get_serializer_class(self):
        if self.action == 'list':
            return JobPostingListSerializer
        if self.action in ['create', 'update', 'partial_update']:
            return JobPostingWriteSerializer
        return JobPostingDetailSerializer
    
    def perform_create(self, serializer):
        from apps.core.permissions import check_entitlement

        employer = acting_employer_profile(self.request.user)
        # Count, check and create under one lock, so parallel requests cannot all take the last unit.
        with entitlements.hold(employer.company):
            active_count = self.get_queryset().filter(
                status__in=["draft", "active", "pending_review"]
            ).count()
            check_entitlement(employer.company, "job_posting", active_count)
            entitlements.check(employer.company, "job_posts_active", current=active_count)

            job_post = serializer.save(
                employer=employer,
                company=employer.company
            )

        # External apply URL: checked in the background. Until it passes the job has no external Apply button.
        if job_post.apply_url:
            from .tasks import queue_apply_url_check
            queue_apply_url_check(job_post)

        # Emit EMPLOYER_JOB_POSTED event
        try:
            emit(
                event_type=EMPLOYER_JOB_POSTED,
                category="employer",
                user=employer.user,
                target_type="job_posting",
                target_id=str(job_post.id),
                data={
                    "job_title": job_post.title,
                    "company": job_post.company.name,
                    "apply_method": "external" if job_post.apply_url else "quick"
                },
                request=None,
            )
        except Exception:
            _log.warning("views.perform_create: suppressed error", exc_info=True)
    
    def perform_update(self, serializer):
        """Only allow updates if job is in draft status"""
        instance = serializer.instance
        if instance.status not in ['draft', 'rejected']:
            from rest_framework.exceptions import ValidationError
            raise ValidationError('Can only edit draft or rejected jobs.')
        old_url = instance.apply_url
        post = serializer.save()
        if post.apply_url != old_url:
            # A new URL starts unverified, whatever the old one was, and is checked again in the background.
            post.apply_url_verified = False
            post.apply_url_checked_at = None
            post.save(update_fields=['apply_url_verified', 'apply_url_checked_at'])
            if post.apply_url:
                from .tasks import queue_apply_url_check
                queue_apply_url_check(post)
    
    @action(detail=True, methods=['post'])
    def publish(self, request, pk=None):
        """Submit job for admin review"""
        job_post = self.get_object()
        
        if job_post.status != 'draft':
            return Response(
                {'error': 'Only draft jobs can be submitted for review'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Validate required fields
        if not job_post.title or not job_post.description or not job_post.requirements:
            return Response(
                {'error': 'Please fill in all required fields (title, description, requirements)'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # An empty apply_url is a quick-apply posting: applications arrive on E-Career.
        job_post.status = 'pending_review'
        job_post.save()

        try:
            from django.contrib.auth import get_user_model
            from apps.notifications.service import create_and_deliver_notification
            User = get_user_model()
            admins = User.objects.filter(role='admin', is_active=True)
            for admin_user in admins:
                # Write to the canonical UserNotification model so it reaches
                # the in-app inbox (which reads notifications.UserNotification).
                create_and_deliver_notification(
                    user=admin_user,
                    notification_type='system',
                    title=f'New job submission: {job_post.title}',
                    message=f'{job_post.company.name} submitted "{job_post.title}" for review.',
                    related_id=str(job_post.id),
                    related_type='job_posting',
                )
        except Exception:
            _log.warning("views.publish: suppressed error", exc_info=True)

        return Response({
            'message': 'Job submitted for review. You will be notified once it is approved.',
            'status': job_post.status
        })
    
    @action(detail=True, methods=['post'])
    def close(self, request, pk=None):
        """Close job posting"""
        job_post = self.get_object()
        
        if job_post.status != 'published':
            return Response(
                {'error': 'Only published jobs can be closed'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        job_post.status = 'closed'
        job_post.save()
        
        # Emit EMPLOYER_JOB_CLOSED event
        try:
            emit(
                event_type=EMPLOYER_JOB_CLOSED,
                category="employer",
                user=job_post.employer.user,
                target_type="job_posting",
                target_id=str(job_post.id),
                data={"job_title": job_post.title, "company": job_post.company.name},
                request=None,
            )
        except Exception:
            _log.warning("views.close: suppressed error", exc_info=True)
        
        # Update linked Job if exists
        if job_post.mirrored_job:
            job_post.mirrored_job.status = 'archived'
            job_post.mirrored_job.quality_state = 'archived'
            job_post.mirrored_job.save(update_fields=['status', 'quality_state'])
        
        return Response({
            'message': 'Job closed successfully',
            'status': job_post.status
        })
    
    @action(detail=True, methods=['post'])
    def reopen(self, request, pk=None):
        """Reopen a closed job"""
        job_post = self.get_object()
        
        if job_post.status != 'closed':
            return Response(
                {'error': 'Only closed jobs can be reopened'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        job_post.status = 'draft'
        job_post.save()
        
        return Response({
            'message': 'Job reopened as draft. Submit for review to publish.',
            'status': job_post.status
        })
    
    @action(detail=True, methods=['get'])
    def applicants(self, request, pk=None):
        """Get applicants for this job"""
        job_post = self.get_object()
        
        applications = JobApplication.objects.filter(
            job=job_post.mirrored_job
        ).select_related('user').order_by('-applied_at')
        
        serializer = JobApplicationSerializer(
            applications,
            many=True,
            context={'request': request}
        )
        
        return Response({
            'job_title': job_post.title,
            'total_applicants': applications.count(),
            'applicants': serializer.data
        })


class JobApplicationViewSet(viewsets.ModelViewSet):
    """
    Job application management (employer view).
    
    GET /api/v1/employer/applications/ - List all applications
    GET /api/v1/employer/applications/{id}/ - Get application detail
    PUT /api/v1/employer/applications/{id}/ - Update application status
    """
    serializer_class = JobApplicationSerializer
    permission_classes = [IsAuthenticated, IsVerifiedEmployer]

    # Mutating an application (status update, shortlist, reject) additionally
    # requires CanViewApplicants (owner/admin/recruiter/hiring_manager) at the
    # object level — a viewer can list but not act on applicants.
    _WRITE_ACTIONS = {'update', 'partial_update', 'shortlist', 'reject'}

    def get_permissions(self):
        if getattr(self, 'action', None) in self._WRITE_ACTIONS:
            return [IsAuthenticated(), IsVerifiedEmployer(), CanViewApplicants(), FeatureEnabled("job_posts_active")()]
        return [IsAuthenticated(), IsVerifiedEmployer(), FeatureEnabled("job_posts_active")()]

    def get_queryset(self):
        employer = acting_employer_profile(self.request.user)
        queryset = JobApplication.objects.filter(
            job__employer_posting__employer=employer
        ).select_related('user', 'job')
        
        # Filter by status
        status_filter = self.request.query_params.get('status')
        if status_filter:
            queryset = queryset.filter(status=status_filter)

        # Filter by job
        job_id = self.request.query_params.get('job_id')
        if job_id:
            queryset = queryset.filter(job_id=job_id)
        
        return queryset.order_by('-applied_at')
    
    def get_serializer_class(self):
        if self.action == 'retrieve':
            return JobApplicationDetailSerializer
        return JobApplicationSerializer

    @action(detail=True, methods=['get'], url_path='cv')
    def download_cv(self, request, pk=None):
        """Stream the applicant's CV, authorization-checked PER REQUEST
        (directive item 16) — this is the fix for the previously-disclosed
        gap where cv_url handed out a bare, predictable, unauthenticated
        media URL (apps.legal SECURITY_MD's own "Known gap" disclosure).
        `get_object()` reuses this ViewSet's `get_queryset` (employer-owned
        applications only) so the same 404-for-other-employers' applicants
        guarantee that already protects the JSON detail view now also
        protects the actual file bytes — not just the metadata record.
        """
        from django.http import FileResponse, Http404
        application = self.get_object()
        if not application.cv_snapshot:
            raise Http404("No CV on this application.")
        try:
            return FileResponse(
                application.cv_snapshot.open("rb"),
                as_attachment=True,
                filename=application.cv_snapshot.name.rsplit("/", 1)[-1],
            )
        except FileNotFoundError:
            raise Http404("CV file is no longer available.")
    
    def update(self, request, *args, **kwargs):
        """Update application status"""
        application = self.get_object()
        
        # Mark as viewed if not already
        if application.status == 'applied':
            application.status = 'viewed'
            application.save()
            
            # Emit EMPLOYER_CANDIDATE_VIEWED event
            try:
                emit(
                    event_type=EMPLOYER_CANDIDATE_VIEWED,
                    category="employer",
                    user=application.job.employer.employer.user,
                    target_type="job_application",
                    target_id=str(application.id),
                    data={
                        "candidate_name": f"{application.user.first_name} {application.user.last_name}",
                        "candidate_email": application.user.email,
                        "job_title": application.job.title,
                    },
                    request=None,
                )
            except Exception:
                _log.warning("views.update: suppressed error", exc_info=True)
        
        return super().update(request, *args, **kwargs)
    
    @action(detail=True, methods=['post'])
    def shortlist(self, request, pk=None):
        """Shortlist an application"""
        application = self.get_object()
        application.status = 'shortlisted'
        application.save()
        
        # Emit EMPLOYER_CANDIDATE_SHORTLISTED event
        try:
            emit(
                event_type=EMPLOYER_CANDIDATE_SHORTLISTED,
                category="employer",
                user=application.job.employer.employer.user,
                target_type="job_application",
                target_id=str(application.id),
                data={
                    "candidate_name": f"{application.user.first_name} {application.user.last_name}",
                    "candidate_email": application.user.email,
                    "job_title": application.job.title,
                },
                request=None,
            )
        except Exception:
            _log.warning("views.shortlist: suppressed error", exc_info=True)
        
        return Response({
            'message': 'Application shortlisted',
            'status': application.status
        })
    
    @action(detail=True, methods=['post'])
    def reject(self, request, pk=None):
        """Reject an application"""
        application = self.get_object()
        application.status = 'rejected'
        application.save()
        
        return Response({
            'message': 'Application rejected',
            'status': application.status
        })


@api_view(['GET'])
@permission_classes([AllowAny, FeatureEnabled("employer_branding")])
def company_search(request):
    """
    Search for companies.
    GET /api/v1/employer/companies/search/?q=<query>
    Used in employer registration to find their company.
    """
    from apps.jobs.models import Company
    
    query = request.query_params.get('q', '')
    if len(query) < 2:
        return Response({'companies': []})
    
    companies = Company.objects.filter(
        name__icontains=query,
        is_active=True
    ).values('id', 'name', 'website', 'industry')[:10]
    
    return Response({
        'companies': list(companies)
    })


# ============================================================================
# Employer Intelligence Views (Phase 4)
# ============================================================================


class KnockoutQuestionViewSet(viewsets.ModelViewSet):
    """
    Knockout question management for employers.
    
    GET /api/v1/employer/knockout-questions/ - List questions
    POST /api/v1/employer/knockout-questions/ - Create question
    PUT /api/v1/employer/knockout-questions/{id}/ - Update question
    DELETE /api/v1/employer/knockout-questions/{id}/ - Delete question
    """
    permission_classes = [IsAuthenticated, IsVerifiedEmployer]
    
    def get_queryset(self):
        return KnockoutQuestion.objects.filter(
            employer=acting_employer_profile(self.request.user)
        )
    
    def get_serializer_class(self):
        if self.action in ['create', 'update', 'partial_update']:
            return KnockoutQuestionCreateSerializer
        return KnockoutQuestionSerializer
    
    def perform_create(self, serializer):
        serializer.save(employer=acting_employer_profile(self.request.user))


class CandidateRankingViewSet(viewsets.ModelViewSet):
    """
    AI-powered candidate ranking for employers.
    
    GET /api/v1/employer/rankings/ - List rankings
    POST /api/v1/employer/rankings/rank/ - Rank candidates for a job
    PUT /api/v1/employer/rankings/{id}/ - Update ranking status
    """
    permission_classes = [IsAuthenticated, IsVerifiedEmployer, FeatureEnabled("ai_ranking")]
    
    def get_queryset(self):
        return CandidateRanking.objects.filter(
            employer=acting_employer_profile(self.request.user)
        ).select_related('user', 'job')
    
    def get_serializer_class(self):
        if self.action in ('update', 'partial_update'):
            return CandidateRankingUpdateSerializer
        return CandidateRankingSerializer
    
    @action(detail=False, methods=['post'],
            permission_classes=[IsAuthenticated, IsVerifiedEmployer, RequiresFeature("ai_ranking", cost=1)])
    def rank(self, request):
        """
        Rank candidates for a job.
        
        POST /api/v1/employer/rankings/rank/
        Body: {
            "job_id": 123,
            "candidate_ids": [1, 2, 3],
            "rank_all": false
        }
        """
        serializer = EmployerRankingRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        job_id = serializer.validated_data['job_id']
        candidate_ids = serializer.validated_data.get('candidate_ids', [])
        rank_all = serializer.validated_data.get('rank_all', False)
        
        employer = acting_employer_profile(self.request.user)
        
        # Get job
        from apps.jobs.models import Job
        try:
            job = Job.objects.get(uuid=job_id)
        except Job.DoesNotExist:
            return Response(
                {'error': 'Job not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        # Get candidates to rank
        if rank_all:
            # Rank all applicants for this job (applicants have implicitly consented)
            from apps.employers.models import JobApplication
            candidates = JobApplication.objects.filter(
                job=job
            ).select_related('user').values_list('user_id', flat=True)
        else:
            # Filter to only discoverable users
            from apps.career.models import CareerProfile
            discoverable_ids = set(
                CareerProfile.objects.filter(
                    user_id__in=candidate_ids, is_discoverable=True
                ).values_list('user_id', flat=True)
            )
            candidates = [uid for uid in candidate_ids if uid in discoverable_ids]
        
        # Use AI ranking service
        from apps.employers.ranking_service import ranking_service
        rankings = ranking_service.rank_candidates(
            job_id=job.id,
            candidate_ids=list(candidates),
            employer=employer,
        )
        
        return Response({
            'job_id': job_id,
            'candidates_ranked': len(rankings),
            'rankings': rankings,
        })


class TalentDiscoveryViewSet(viewsets.ModelViewSet):
    """
    Talent discovery tracking for employers.
    
    GET /api/v1/employer/talent-discoveries/ - List discoveries
    POST /api/v1/employer/talent-discoveries/ - Create discovery
    """
    permission_classes = [IsAuthenticated, IsVerifiedEmployer, FeatureEnabled("candidate_search")]
    
    def get_queryset(self):
        from apps.career.models import CareerProfile
        discoverable_user_ids = CareerProfile.objects.filter(
            is_discoverable=True
        ).values_list('user_id', flat=True)
        return TalentDiscovery.objects.filter(
            employer=acting_employer_profile(self.request.user),
            user_id__in=discoverable_user_ids
        ).select_related('user')
    
    def get_serializer_class(self):
        if self.action == 'create':
            return TalentDiscoveryCreateSerializer
        return TalentDiscoverySerializer

    def perform_create(self, serializer):
        from apps.career.models import CareerProfile
        from apps.core.permissions import check_entitlement

        employer = acting_employer_profile(self.request.user)
        month_start = entitlements.billing_month_start()  # the month turns at midnight in Cairo
        monthly_count = TalentDiscovery.objects.filter(
            employer=employer, created_at__gte=month_start
        ).count()
        check_entitlement(employer.company, "candidate_search", monthly_count)
        entitlements.check(employer.company, "candidate_search", current=monthly_count)

        user = serializer.validated_data.get('user')
        discoverable = CareerProfile.objects.filter(user=user, is_discoverable=True).exists() if user else False
        if user and not discoverable:
            from rest_framework.exceptions import ValidationError
            raise ValidationError('This user has not opted in to employer discovery.')
        serializer.save(employer=employer, was_discoverable_at_creation=discoverable)


class TalentPoolViewSet(viewsets.ModelViewSet):
    """
    Talent Pool management for employers.

    list: GET /api/v1/employer/talent-pools/
    create: POST /api/v1/employer/talent-pools/
    retrieve: GET /api/v1/employer/talent-pools/{id}/
    update: PUT /api/v1/employer/talent-pools/{id}/
    destroy: DELETE /api/v1/employer/talent-pools/{id}/
    """
    permission_classes = [IsAuthenticated, IsVerifiedEmployer, FeatureEnabled("talent_pools")]

    def get_queryset(self):
        # NOTE: previously this annotated candidate_count=Count('candidates'),
        # which collides with the TalentPool.candidate_count model @property
        # (no setter) — Django's ORM tries to setattr the annotated value onto
        # that property on every row, raising AttributeError on ANY call that
        # touches this queryset (list/retrieve/add_candidate/remove_candidate/
        # update_candidate/rank_pool all go through get_object()->get_queryset()).
        # This was a severe pre-existing bug (the whole Talent Pool feature was
        # unreachable) with no test coverage to catch it. Fixed by dropping the
        # annotation; TalentPoolSerializer now reads candidate_count via the
        # model property instead (see serializers.py).
        return TalentPool.objects.filter(
            employer=acting_employer_profile(self.request.user)
        )

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return TalentPoolDetailSerializer
        return TalentPoolSerializer

    def perform_create(self, serializer):
        from apps.core.permissions import check_entitlement
        employer = acting_employer_profile(self.request.user)
        # Admin-configurable gate: plan.feature_flags["talent_pool"] == False blocks.
        # No subscription / flag unset => allowed (keeps platform usable).
        check_entitlement(employer.company, "feature", feature="talent_pool")
        entitlements.check(employer.company, "talent_pools")
        serializer.save(employer=employer)

    @action(detail=True, methods=['post'])
    def add_candidate(self, request, pk=None):
        """Add a candidate to this pool (only discoverable users)."""
        pool = self.get_object()
        serializer = AddCandidateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        from django.contrib.auth import get_user_model
        from apps.career.models import CareerProfile
        User = get_user_model()
        user = get_object_or_404(User, id=serializer.validated_data['user_id'])

        if not CareerProfile.objects.filter(user=user, is_discoverable=True).exists():
            return Response(
                {'error': 'This user has not opted in to employer discovery.'},
                status=status.HTTP_403_FORBIDDEN
            )

        candidate, created = TalentPoolCandidate.objects.get_or_create(
            pool=pool,
            user=user,
            defaults={
                'tags': serializer.validated_data.get('tags', []),
                'notes': serializer.validated_data.get('notes', ''),
                'source': serializer.validated_data.get('source', 'manual'),
                'was_discoverable_at_creation': True,
            }
        )

        if not created:
            return Response(
                {'error': 'Candidate already in this pool'},
                status=status.HTTP_409_CONFLICT
            )

        return Response(
            TalentPoolCandidateSerializer(candidate).data,
            status=status.HTTP_201_CREATED
        )

    @action(detail=True, methods=['delete'], url_path='remove-candidate/(?P<user_id>[0-9]+)')
    def remove_candidate(self, request, pk=None, user_id=None):
        """Remove a candidate from this pool."""
        pool = self.get_object()
        deleted, _ = TalentPoolCandidate.objects.filter(pool=pool, user_id=user_id).delete()
        if deleted == 0:
            return Response({'error': 'Candidate not in pool'}, status=status.HTTP_404_NOT_FOUND)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['patch'], url_path='update-candidate/(?P<user_id>[0-9]+)')
    def update_candidate(self, request, pk=None, user_id=None):
        """Update candidate notes/tags/rating in this pool."""
        pool = self.get_object()
        candidate = get_object_or_404(TalentPoolCandidate, pool=pool, user_id=user_id)

        if 'tags' in request.data:
            candidate.tags = request.data['tags']
        if 'notes' in request.data:
            candidate.notes = request.data['notes']
        if 'rating' in request.data:
            candidate.rating = request.data['rating']
        candidate.save()

        return Response(TalentPoolCandidateSerializer(candidate).data)

    @action(detail=True, methods=['post'], url_path='rank')
    def rank_pool(self, request, pk=None):
        """Rank all candidates in this pool against a job."""
        pool = self.get_object()
        job_id = request.data.get('job_id')
        if not job_id:
            return Response(
                {'error': 'job_id is required'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Privacy: only rank candidates who are STILL opted in right now —
        # a withdrawn candidate must not be served up for ranking either.
        candidate_ids = list(
            pool.active_candidates().values_list('user_id', flat=True)
        )
        if not candidate_ids:
            return Response({'rankings': [], 'candidates_ranked': 0})

        from apps.employers.ranking_service import ranking_service
        employer = acting_employer_profile(request.user)
        rankings = ranking_service.rank_candidates(
            job_id=int(job_id),
            candidate_ids=candidate_ids,
            employer=employer,
        )
        return Response({
            'pool_id': str(pool.uuid),
            'job_id': job_id,
            'candidates_ranked': len(rankings),
            'rankings': rankings,
        })


@api_view(['GET'])
@permission_classes([IsAuthenticated, IsVerifiedEmployer, FeatureEnabled("ai_ranking")])
def ats_gap_analysis(request, posting_id):
    """
    Analyze a job posting for ATS quality gaps.

    GET /api/v1/employer/postings/{id}/ats-analysis/
    """
    from .ats_gap_service import ats_gap_analyzer

    posting = get_object_or_404(
        JobPosting,
        id=posting_id,
        employer=acting_employer_profile(request.user)
    )
    analysis = ats_gap_analyzer.analyze(posting)
    return Response({'success': True, 'data': analysis})



class EmployerTeamViewSet(viewsets.ViewSet):
    """Manage employer team members (multi-seat hiring teams)."""
    permission_classes = [IsAuthenticated, IsEmployer]

    def get_permissions(self):
        # `accept` must be reachable by an invitee who is NOT yet an employer
        # (their only membership is pending, so IsEmployer would wrongly block
        # them). The action itself verifies a real pending invite exists.
        if getattr(self, 'action', None) == 'accept':
            return [IsAuthenticated(), FeatureEnabled("seats")()]
        return [IsAuthenticated(), IsEmployer(), FeatureEnabled("seats")()]

    def _get_company(self, user):
        if hasattr(user, 'employer_profile'):
            return user.employer_profile.company
        membership = EmployerTeamMember.objects.filter(
            user=user, is_active=True, accepted_at__isnull=False
        ).first()
        return membership.company if membership else None

    def _can_manage_team(self, user, company):
        """Only a company owner/admin may invite/change/remove team members.

        Rule (closes the gap where any active member could manage the team):
          - platform admin: allowed.
          - if the user has a restricting team membership (viewer/recruiter/
            hiring_manager) on this company: DENIED, even if they also hold an
            EmployerProfile — team role is the authority.
          - owner/admin team membership: allowed.
          - otherwise the EmployerProfile holder for this company (the creator)
            is treated as owner: allowed.
        """
        if getattr(user, 'role', None) == 'admin':
            return True
        membership = EmployerTeamMember.objects.filter(
            user=user, company=company, is_active=True, accepted_at__isnull=False
        ).first()
        if membership:
            return membership.role in ('owner', 'admin')
        prof = getattr(user, 'employer_profile', None)
        return bool(prof and prof.company_id == getattr(company, 'id', None))

    def list(self, request):
        company = self._get_company(request.user)
        if not company:
            return Response({'success': False, 'error': 'No company found.'}, status=status.HTTP_404_NOT_FOUND)
        members = EmployerTeamMember.objects.filter(
            company=company
        ).select_related('user', 'company', 'invited_by')
        return Response({
            'success': True,
            'data': EmployerTeamMemberSerializer(members, many=True).data,
        })

    @action(detail=False, methods=['post'])
    def invite(self, request):
        company = self._get_company(request.user)
        if not company:
            return Response({'success': False, 'error': 'No company found.'}, status=status.HTTP_404_NOT_FOUND)
        if not self._can_manage_team(request.user, company):
            return Response({'success': False, 'error': 'Only a company owner or admin can manage the team.'}, status=status.HTTP_403_FORBIDDEN)

        serializer = EmployerTeamInviteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Seat entitlement: an active member (accepted or pending) consumes a
        # seat. Enforce the plan's seat_limit server-side (raises PermissionDenied
        # -> 403) before creating another one. No active plan => unlimited.
        # Count, check and create under one lock, so parallel invites cannot all take the last seat.
        with entitlements.hold(company):
            from apps.core.permissions import check_entitlement
            active_seats = EmployerTeamMember.objects.filter(
                company=company, is_active=True,
            ).count()
            check_entitlement(company, "seats", current_count=active_seats)
            entitlements.check(company, "seats", current=active_seats)

            from django.contrib.auth import get_user_model
            User = get_user_model()
            email = serializer.validated_data['email']
            role = serializer.validated_data['role']
            target_user = User.objects.filter(email=email).first()

            # Already a member (registered) or already an outstanding email invite?
            if target_user:
                existing = EmployerTeamMember.objects.filter(user=target_user, company=company).first()
            else:
                existing = EmployerTeamMember.objects.filter(
                    invite_email__iexact=email, company=company, user__isnull=True
                ).first()
            if existing:
                return Response({
                    'success': False,
                    'error': 'This person is already invited or on the team.',
                    'data': EmployerTeamMemberSerializer(existing).data,
                }, status=status.HTTP_409_CONFLICT)

            member = EmployerTeamMember.objects.create(
                user=target_user,                       # None => pending email invite
                invite_email='' if target_user else email,
                company=company,
                role=role,
                invited_by=request.user,
            )
        emit(
            event_type=EMPLOYER_TEAM_INVITED,
            category='employer',
            user=request.user,
            target_type='company',
            target_id=str(company.id),
            data={'email': email, 'role': role, 'registered': bool(target_user)},
            request=request,
        )
        return Response({
            'success': True,
            'pending_registration': not bool(target_user),
            'data': EmployerTeamMemberSerializer(member).data,
        }, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['post'])
    def accept(self, request):
        from django.utils import timezone
        # Link any pending email invite addressed to this user's email first,
        # so someone invited before registering can accept after signing up.
        pending_email_invites = EmployerTeamMember.objects.filter(
            user__isnull=True, invite_email__iexact=request.user.email, is_active=True,
        )
        for inv in pending_email_invites:
            # Respect the unique_together(user, company): skip if already linked.
            if not EmployerTeamMember.objects.filter(user=request.user, company=inv.company).exists():
                inv.user = request.user
                inv.save(update_fields=['user'])

        membership = EmployerTeamMember.objects.filter(
            user=request.user, is_active=True, accepted_at__isnull=True
        ).first()
        if not membership:
            return Response({'success': False, 'error': 'No pending invitation.'}, status=status.HTTP_404_NOT_FOUND)
        membership.accepted_at = timezone.now()
        membership.save(update_fields=['accepted_at'])
        emit(
            event_type=EMPLOYER_TEAM_JOINED,
            category='employer',
            user=request.user,
            target_type='company',
            target_id=str(membership.company_id),
            data={'role': membership.role},
            request=request,
        )
        return Response({'success': True, 'data': EmployerTeamMemberSerializer(membership).data})

    def partial_update(self, request, pk=None):
        company = self._get_company(request.user)
        if not self._can_manage_team(request.user, company):
            return Response({'success': False, 'error': 'Only a company owner or admin can manage the team.'}, status=status.HTTP_403_FORBIDDEN)
        member = get_object_or_404(EmployerTeamMember, pk=pk, company=company)
        new_role = request.data.get('role')
        if new_role and new_role in dict(EmployerTeamMember.ROLE_CHOICES):
            member.role = new_role
            member.save(update_fields=['role'])
        return Response({'success': True, 'data': EmployerTeamMemberSerializer(member).data})

    def destroy(self, request, pk=None):
        company = self._get_company(request.user)
        if not self._can_manage_team(request.user, company):
            return Response({'success': False, 'error': 'Only a company owner or admin can manage the team.'}, status=status.HTTP_403_FORBIDDEN)
        member = get_object_or_404(EmployerTeamMember, pk=pk, company=company)
        member.is_active = False
        member.save(update_fields=['is_active'])
        return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(['POST'])
@permission_classes([IsAuthenticated, FeatureEnabled("employer_branding")])
def create_company(request):
    """Create a NEW company and make the caller its owner (Sections 15-16).

    Atomic: Company + owner EmployerProfile + owner EmployerTeamMember + role
    elevation. Rejects if the user already has an employer profile.
    POST /api/v1/employer/companies/create/
    """
    from django.db import transaction as db_txn
    from django.utils import timezone
    from django.utils.text import slugify
    from apps.jobs.models import Company
    import uuid as _uuid

    if hasattr(request.user, 'employer_profile'):
        return Response({'success': False, 'error': 'You already have an employer profile.'},
                        status=status.HTTP_400_BAD_REQUEST)

    name = (request.data.get('name') or '').strip()
    if not name:
        return Response({'success': False, 'error': 'Company name is required.'},
                        status=status.HTTP_400_BAD_REQUEST)

    # Unique slug.
    base = slugify(name) or f"company-{_uuid.uuid4().hex[:8]}"
    slug = base
    i = 1
    while Company.objects.filter(slug=slug).exists():
        i += 1
        slug = f"{base}-{i}"

    with db_txn.atomic():
        org_type = request.data.get('org_type', 'business') or 'business'
        if org_type not in dict(Company.ORG_TYPE_CHOICES):
            org_type = 'business'
        company = Company.objects.create(
            name=name,
            slug=slug,
            org_type=org_type,
            industry=request.data.get('industry', '') or 'technology',
            website=request.data.get('website', '') or '',
            description=request.data.get('description', '') or '',
            size=request.data.get('size', '') or '',
            headquarters=request.data.get('headquarters', '') or '',
            is_active=True,
            is_verified=False,
        )
        employer = EmployerProfile.objects.create(
            user=request.user, company=company,
            job_title=request.data.get('job_title', '') or 'Owner',
            phone=request.data.get('phone', '') or '',
        )
        EmployerTeamMember.objects.create(
            user=request.user, company=company, role='owner',
            is_active=True, accepted_at=timezone.now(), invited_by=request.user,
        )
        request.user.role = 'employer'
        request.user.save(update_fields=['role'])

    return Response({
        'success': True,
        'data': {
            'company': {'id': str(company.id), 'name': company.name, 'slug': company.slug},
            'employer': EmployerProfileSerializer(employer).data,
        },
        'message': 'Company created. Awaiting verification.',
    }, status=status.HTTP_201_CREATED)


@api_view(['GET'])
@permission_classes([IsAuthenticated, IsEmployer, FeatureEnabled("job_posts_active")])
def insider_connections(request, company_id):
    """GET /api/v1/employer/connections/{company_id}/ — find people at a company.
    Employer-gated: this is a hiring/sourcing capability, not a job-seeker one."""
    from apps.employers.connections_service import connections_service
    from apps.jobs.models import Company
    try:
        result = connections_service.find_connections(company_id, requesting_user=request.user)
        return Response({'success': True, 'data': result, 'message': '', 'errors': None})
    except Company.DoesNotExist:
        return Response(
            {'success': False, 'data': None, 'message': 'Company not found', 'errors': None},
            status=status.HTTP_404_NOT_FOUND,
        )
    except Exception:
        _log.exception('%s failed', __name__)
        return Response(
            {'success': False, 'data': None, 'message': _INTERNAL_ERROR, 'errors': None},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


# ============================================================================
# Quick-Apply Views (Item 5.3)
# ============================================================================


@api_view(['POST'])
@permission_classes([IsAuthenticated, FeatureEnabled("assisted_apply"), RequiresFeature("assisted_apply", cost=1)])
def quick_apply_prepare(request, job_id):
    """
    Prepare application data from the user's CareerProfile for review.

    POST /api/v1/employer/quick-apply/{job_id}/prepare/

    Returns mapped fields the user can review before manually submitting
    on the employer's site.  Does NOT auto-submit.
    """
    from apps.jobs.models import Job
    from .quick_apply_service import quick_apply_service

    try:
        job = Job.objects.select_related('company').get(uuid=job_id)
    except Job.DoesNotExist:
        return Response(
            {'success': False, 'data': None, 'message': 'Job not found', 'errors': None},
            status=status.HTTP_404_NOT_FOUND,
        )

    try:
        result = quick_apply_service.prepare_application(request.user, job)
        return Response({
            'success': True,
            'data': result,
            'message': 'Application data prepared for review.',
            'errors': None,
        })
    except Exception:
        _log.exception('%s failed', __name__)
        return Response(
            {'success': False, 'data': None, 'message': _INTERNAL_ERROR, 'errors': None},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@api_view(['POST'])
@permission_classes([IsAuthenticated, FeatureEnabled("assisted_apply")])
def quick_apply_record(request, job_id):
    """
    Record that the user clicked through to apply on the employer's site.

    POST /api/v1/employer/quick-apply/{job_id}/record/
    """
    from apps.jobs.models import Job
    from .quick_apply_service import quick_apply_service

    try:
        job = Job.objects.get(uuid=job_id)
    except Job.DoesNotExist:
        return Response(
            {'success': False, 'data': None, 'message': 'Job not found', 'errors': None},
            status=status.HTTP_404_NOT_FOUND,
        )

    try:
        result = quick_apply_service.record_application(
            request.user,
            job,
            method=request.data.get('method', 'quick_apply'),
        )
        if result.get('platform_posted'):
            from apps.jobs.tracker import mark_applied

            mark_applied(request.user, job)
        from django.utils.translation import gettext as _t

        if result.get('platform_posted'):
            message = _t('Marked as applied on your board.')
        elif result['created']:
            message = 'Application recorded.'
        else:
            message = 'You have already applied to this job.'
        return Response({
            'success': True,
            'data': result,
            'message': message,
            'errors': None,
        })
    except Exception:
        _log.exception('%s failed', __name__)
        return Response(
            {'success': False, 'data': None, 'message': _INTERNAL_ERROR, 'errors': None},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

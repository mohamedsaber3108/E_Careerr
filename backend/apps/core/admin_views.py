from django.db import transaction
from rest_framework import generics, filters, status
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser, FormParser
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema, extend_schema_view
from apps.core.models import FeatureFlag, ActivityLog, Media, PlatformConfig
from apps.core.serializers import FeatureFlagSerializer, ActivityLogSerializer, MediaSerializer, PlatformConfigSerializer
from apps.accounts.mfa import RequiresStepUp
from apps.core.audit import AuditWriteFailed, record_strict
from apps.core.permissions import IsAdminRole
from apps.core.pagination import StandardPagination


@extend_schema(tags=["Feature Flags"])
class FeatureFlagListView(generics.ListAPIView):
    """List all feature flags."""

    permission_classes = [IsAdminRole]
    serializer_class = FeatureFlagSerializer
    queryset = FeatureFlag.objects.all()
    filter_backends = [filters.OrderingFilter]
    ordering = ["key"]
    pagination_class = None  # Return all flags (small dataset)


@extend_schema(tags=["Feature Flags"])
class FeatureFlagDetailView(generics.RetrieveUpdateAPIView):
    """Retrieve or update a feature flag."""

    permission_classes = [IsAdminRole]
    serializer_class = FeatureFlagSerializer
    queryset = FeatureFlag.objects.all()
    lookup_field = "uuid"

    def get_permissions(self):
        # The main switch is the kill switch for a whole feature: changing it needs a fresh authenticator code.
        perms = super().get_permissions()
        if self.request.method in ("PUT", "PATCH"):
            perms.append(RequiresStepUp())
        return perms

    def update(self, request, *args, **kwargs):
        # Plan limits stay off while a value in use is only a suggestion (apps/payments/enforcement_guard.py).
        from apps.payments import enforcement_guard

        blocked = enforcement_guard.check_request(request, self.get_object())
        if blocked is not None:
            return blocked
        try:
            return super().update(request, *args, **kwargs)
        except AuditWriteFailed:
            return Response(
                {"success": False, "data": None, "errors": {"code": "audit_unavailable"},
                 "message": "The change was not saved because the audit log could not be written. Try again."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

    def perform_update(self, serializer):
        before = {"is_enabled": serializer.instance.is_enabled}
        with transaction.atomic():  # no audit row, no change
            obj = serializer.save()
            record_strict(
                request=self.request, action="flags.global.set", target=f"flag:{obj.key}", result="allowed",
                status_code=200, reason=str(self.request.data.get("reason") or "")[:500], before=before,
                after={"is_enabled": obj.is_enabled},
            )
            override = getattr(self.request, "enforcement_override", None)
            if override:
                record_strict(
                    request=self.request, action="flags.enforcement.override", target=f"flag:{obj.key}",
                    result="allowed", status_code=200, reason=str(self.request.data.get("reason") or "")[:500],
                    before={"is_enabled": before["is_enabled"], "unapproved_plans": override},
                    after={"is_enabled": True, "overrode": "unapproved plan values"},
                )


@extend_schema(tags=["Analytics"])
class ActivityLogListView(generics.ListAPIView):
    """List admin activity logs."""

    permission_classes = [IsAdminRole]
    serializer_class = ActivityLogSerializer
    queryset = ActivityLog.objects.select_related("user").all()
    pagination_class = StandardPagination
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ["action", "target_type"]
    ordering = ["-created_at"]


@extend_schema(tags=["Analytics"])
class MediaListView(generics.ListCreateAPIView):
    """List or upload media files."""

    permission_classes = [IsAdminRole]
    serializer_class = MediaSerializer
    queryset = Media.objects.select_related("uploaded_by").all()
    pagination_class = StandardPagination
    parser_classes = [MultiPartParser, FormParser]

    def perform_create(self, serializer):
        file = self.request.FILES.get("file")
        serializer.save(
            uploaded_by=self.request.user,
            filename=file.name if file else "",
            size=file.size if file else 0,
            mime_type=file.content_type if file else "",
        )


@extend_schema(tags=["Analytics"])
class MediaDetailView(generics.RetrieveDestroyAPIView):
    """Retrieve or delete a media file."""

    permission_classes = [IsAdminRole]
    serializer_class = MediaSerializer
    queryset = Media.objects.all()
    lookup_field = "uuid"


@extend_schema(tags=["Platform Config"])
class PlatformConfigView(generics.RetrieveUpdateAPIView):
    """Retrieve or update the singleton PlatformConfig."""

    permission_classes = [IsAdminRole]
    serializer_class = PlatformConfigSerializer

    def get_object(self):
        obj, _ = PlatformConfig.objects.get_or_create(pk=1)
        return obj

    def perform_update(self, serializer):
        serializer.save(updated_by=self.request.user)

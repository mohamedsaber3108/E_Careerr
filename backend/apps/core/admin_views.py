from django.db import transaction
from apps.core.filters import SafeOrderingFilter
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
    filter_backends = [SafeOrderingFilter]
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
        old_maturity = serializer.instance.maturity
        with transaction.atomic():  # no audit row, no change
            obj = serializer.save()
            if obj.maturity != old_maturity:
                record_strict(
                    request=self.request, action="flags.maturity.set", target=f"flag:{obj.key}", result="allowed",
                    status_code=200, reason=str(self.request.data.get("reason") or "")[:500],
                    before={"maturity": old_maturity}, after={"maturity": obj.maturity},
                )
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
    filter_backends = [DjangoFilterBackend, SafeOrderingFilter]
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

    ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf"}

    def perform_create(self, serializer):
        """Admin media library: raster images and PDFs only (no SVG, which can carry script); the real type is
        checked, images are re-encoded without EXIF, and the stored name is random."""
        import os

        from django.core.files.uploadedfile import SimpleUploadedFile
        from rest_framework.exceptions import ValidationError

        from apps.core.upload_security import UploadValidator, random_upload_name, sanitize_image

        file = self.request.FILES.get("file")
        if file is None:
            raise ValidationError({"file": "No file uploaded."})
        shown_name = os.path.basename(file.name or "")
        shown_name = "".join(ch for ch in shown_name if ch.isprintable() and ch not in "\x00/\\")[:200]
        ok, error = UploadValidator(allowed_extensions=self.ALLOWED_EXTENSIONS).validate(file)
        if not ok:
            raise ValidationError({"file": error})
        if file.name.lower().endswith(".pdf"):
            mime = "application/pdf"
            stored = file
        else:
            data, ext, error = sanitize_image(file)
            if error:
                raise ValidationError({"file": error})
            mime = {".png": "image/png", ".jpg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}[ext]
            stored = SimpleUploadedFile(random_upload_name(f"media{ext}"), data)
        serializer.save(
            file=stored,
            uploaded_by=self.request.user,
            filename=shown_name or "upload",
            size=stored.size,
            mime_type=mime,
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

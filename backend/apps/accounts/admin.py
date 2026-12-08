"""
Admin configuration for User model using django-unfold.
Phase 3C: Admin Dashboard Extensions
Phase G4: GDPR Compliance Models
"""
import logging

from django.conf import settings
from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.db import transaction
from django.shortcuts import render
from django.template.loader import render_to_string
from django.utils.encoding import force_bytes
from django.utils.html import format_html
from django.utils.http import urlsafe_base64_encode
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin, TabularInline
from unfold.contrib.filters.admin import RangeDateFilter
from unfold.decorators import display

from apps.accounts.admin_people import (
    DropOffFilter, MergeActionForm, MfaStatusFilter, PlanFilter, RoleInlineMixin, action_reason,
)
from apps.accounts import admin_merge
from apps.accounts import webauthn_admin_pages  # noqa: F401  (registers /admin/security-keys/)
from apps.accounts.models import User
from apps.core.admin_stepup import submit_for_approval
from apps.core.models import AdminUserNote
from apps.accounts.models_gdpr import DataExportRequest, AccountDeletionRequest

logger = logging.getLogger(__name__)


class AdminNoteInline(RoleInlineMixin, TabularInline):
    """Internal notes on this person, newest first. Read-only here: notes are added with the "Add note" action."""

    model = AdminUserNote
    fk_name = "user"
    extra = 0
    fields = ("created_at", "author", "text")
    readonly_fields = fields
    can_delete = False
    can_edit = False
    view_code = "users.view"
    manage_code = "users.manage"
    verbose_name = _("internal note")
    verbose_name_plural = _("internal notes")


@admin.register(User)
class UserAdmin(ModelAdmin, BaseUserAdmin):
    """
    User directory (spec 01 requirement 7, master spec 5.1 to 5.3).

    Shows role, admin roles, 2-step sign-in state, plan and last sign-in. The password hash is never shown.
    State changes (suspend, reactivate, password reset, note) need a reason, are audited, and follow the same
    rules as the old console: nobody changes their own account, and only a Super Admin changes a staff account.
    """
    action_form = MergeActionForm
    list_display = [
        "email", "full_name", "role_badge", "admin_roles_display", "status_badge", "mfa_badge",
        "is_active", "last_login", "date_joined",
    ]
    list_filter = [
        "role", "status", "is_active", "is_deleted", MfaStatusFilter, PlanFilter, DropOffFilter,
        ("date_joined", RangeDateFilter), ("last_login", RangeDateFilter),
    ]
    list_filter_submit = True
    list_select_related = ["staff_mfa"]
    date_hierarchy = "date_joined"
    search_fields = ["email", "first_name", "last_name"]
    ordering = ["-date_joined"]
    inlines = [AdminNoteInline]
    readonly_fields = [
        "uuid", "created_at", "updated_at", "last_login", "deleted_at", "admin_roles_display", "mfa_badge",
 "user_360",
    ]

    @admin.display(description="360")
    def user_360(self, obj):
        from apps.core.admin_360 import link_for_user

        return link_for_user(obj.pk) if obj.pk else ""

    fieldsets = (
        (_("Identity"), {
            "fields": ("uuid", "user_360", "email", "first_name", "last_name", "avatar")
        }),
        (_("Role & Status"), {
            "fields": ("role", "status", "is_active", "is_staff", "is_superuser", "admin_roles_display")
        }),
        (_("2-step sign-in"), {
            "fields": ("mfa_badge",)
        }),
        (_("Soft Delete"), {
            "fields": ("is_deleted", "deleted_at")
        }),
        (_("Timestamps"), {
            "fields": ("created_at", "updated_at", "last_login")
        }),
        (_("Permissions"), {
            "fields": ("groups", "user_permissions")
        }),
    )

    add_fieldsets = (
        (None, {
            "fields": ("email", "first_name", "last_name", "password1", "password2", "role")
        }),
    )

    @display(description=_("Name"))
    def full_name(self, obj):
        return obj.get_full_name()

    @display(
        description=_("Role"),
        label={
            "admin": "purple",
            "employer": "blue",
            "job_seeker": "green",
        }
    )
    def role_badge(self, obj):
        return obj.get_role_display()

    @display(
        description=_("Status"),
        label={
            "active": "success",
            "inactive": "warning",
            "banned": "danger",
        }
    )
    def status_badge(self, obj):
        return obj.get_status_display()

    @display(description=_("Admin roles"))
    def admin_roles_display(self, obj):
        from apps.core import rbac

        roles = sorted(rbac.user_roles(obj))
        return ", ".join(roles) if roles else "-"

    @display(
        description=_("2-step sign-in"),
        label={"enrolled": "success", "pending": "warning", "off": "info"},
    )
    def mfa_badge(self, obj):
        device = getattr(obj, "staff_mfa", None) if obj.pk else None
        if device is None:
            return "off", _("Not enrolled")
        return ("enrolled", _("Enrolled")) if device.confirmed else ("pending", _("Started, not confirmed"))

    def save_model(self, request, obj, form, change):
        # Spec 6.4: making somebody a Super Admin needs a second Super Admin. The flag is not saved here.
        if change and obj.is_superuser and "is_superuser" in form.changed_data:
            from apps.core import admin_sensitive

            obj.is_superuser = False
            admin_sensitive.request_superuser(request, obj)
        super().save_model(request, obj, form, change)

    @admin.action(description=_("Promote to admin role"))
    def make_admin(self, request, queryset):
        count = queryset.update(role="admin")
        self.message_user(request, f"{count} users promoted to admin.")

    @admin.action(description=_("Ban selected users"))
    def ban_users(self, request, queryset):
        from apps.core.models import ActivityLog
        count = queryset.update(status="banned", is_active=False)
        for user in queryset:
            ActivityLog.objects.create(
                user=request.user,
                action="ban_user",
                target_type="User",
                target_id=str(user.pk),
                metadata={"email": user.email},
            )
        self.message_user(request, f"{count} users banned.")

    @admin.action(description=_("Restore selected users"))
    def restore_users(self, request, queryset):
        from apps.core.models import ActivityLog
        count = queryset.update(status="active", is_active=True, is_deleted=False, deleted_at=None)
        for user in queryset:
            ActivityLog.objects.create(
                user=request.user,
                action="restore_user",
                target_type="User",
                target_id=str(user.pk),
                metadata={"email": user.email},
            )
        self.message_user(request, f"{count} users restored.")

    # ── Support actions (spec 01 requirement 7.3) ─────────────────────────────
    def _may_change(self, request, target) -> bool:
        """Not yourself; a staff account only by a Super Admin. Says why when it refuses."""
        from apps.core.admin_user_views import _protected

        if target.pk == request.user.pk:
            self.message_user(request, _("%(email)s: you cannot change your own account.") % {"email": target.email},
                              level=messages.WARNING)
            return False
        if _protected(request, target):
            self.message_user(request, _("%(email)s: only a Super Admin can change a staff account.")
                              % {"email": target.email}, level=messages.WARNING)
            return False
        return True

    def _set_active(self, request, queryset, *, active: bool):
        from apps.core.audit import record_strict

        reason = action_reason(self, request)
        if reason is None:
            return
        done = 0
        for u in queryset:
            if not self._may_change(request, u):
                continue
            with transaction.atomic():
                before = {"is_active": u.is_active}
                u.is_active = active
                u.save(update_fields=["is_active"])
                if not active:
                    _revoke_sessions(u)
                record_strict(request=request, action="users.reactivate" if active else "users.suspend",
                              target=f"user:{u.pk}", result="allowed", status_code=200, reason=reason,
                              before=before, after={"is_active": active})
            done += 1
        self.message_user(request, _("%(n)d account(s) updated.") % {"n": done})

    @admin.action(description=_("Suspend (sign out everywhere)"), permissions=["change"])
    def suspend_users(self, request, queryset):
        self._set_active(request, queryset, active=False)

    @admin.action(description=_("Reactivate"), permissions=["change"])
    def reactivate_users(self, request, queryset):
        self._set_active(request, queryset, active=True)

    @admin.action(description=_("Send password reset e-mail"), permissions=["change"])
    def send_password_reset(self, request, queryset):
        """Sends the normal reset link. The password is never shown. The audit row is written first."""
        from apps.core.audit import record_strict

        reason = action_reason(self, request)
        if reason is None:
            return
        sent = 0
        for u in queryset:
            if not u.is_active:
                self.message_user(request, _("%(email)s: the account is not active.") % {"email": u.email},
                                  level=messages.WARNING)
                continue
            if not self._may_change(request, u):
                continue
            with transaction.atomic():
                record_strict(request=request, action="users.password_reset_sent", target=f"user:{u.pk}",
                              result="allowed", status_code=200, reason=reason)
            uid = urlsafe_base64_encode(force_bytes(u.pk))
            link = (f"{getattr(settings, 'FRONTEND_URL', 'http://localhost:5173')}/reset-password"
                    f"?uid={uid}&token={default_token_generator.make_token(u)}")
            try:
                send_mail(
                    subject="Reset your USAM password", message=f"Click to reset your password: {link}",
                    from_email=settings.DEFAULT_FROM_EMAIL, recipient_list=[u.email],
                    html_message=render_to_string("emails/password_reset.html", {"user": u, "reset_link": link}),
                    fail_silently=False,
                )
                sent += 1
            except Exception:
                logger.exception("admin_password_reset_mail_failed")
                self.message_user(request, _("%(email)s: the e-mail could not be sent.") % {"email": u.email},
                                  level=messages.ERROR)
        self.message_user(request, _("%(n)d reset e-mail(s) sent.") % {"n": sent})

    @admin.action(description=_("Add internal note"), permissions=["change"])
    def add_note(self, request, queryset):
        from apps.core.audit import record_strict

        text = action_reason(self, request, limit=2000)
        if text is None:
            return
        for u in queryset:
            with transaction.atomic():
                AdminUserNote.objects.create(user=u, author=request.user, text=text)
                record_strict(request=request, action="users.note", target=f"user:{u.pk}", result="allowed",
                              status_code=201, reason="note added", after={"length": len(text)})
        self.message_user(request, _("Note added to %(n)d account(s).") % {"n": queryset.count()})

    # ── Verify e-mail and merge duplicates (M5.2b, M5.2c) ─────────────────────
    def _set_verified(self, request, queryset, verified: bool):
        from apps.core.audit import record_strict

        reason = action_reason(self, request)
        if reason is None:
            return
        done = 0
        for u in queryset:
            if not self._may_change(request, u):
                continue
            with transaction.atomic():
                before, after = admin_merge.set_email_verified(u, verified)
                record_strict(request=request, action="users.verify_email" if verified else "users.unverify_email",
                              target=f"user:{u.pk}", result="allowed", status_code=200, reason=reason,
                              before={"email_verified": before}, after={"email_verified": after})
            done += 1
        self.message_user(request, _("%(n)d account(s) updated.") % {"n": done})

    @admin.action(description=_("Mark e-mail as verified"), permissions=["change"])
    def verify_email(self, request, queryset):
        self._set_verified(request, queryset, True)

    @admin.action(description=_("Mark e-mail as not verified"), permissions=["change"])
    def unverify_email(self, request, queryset):
        self._set_verified(request, queryset, False)

    @admin.action(description=_("Merge into another account (needs approval)"), permissions=["change"])
    def merge_into(self, request, queryset):
        """Select the duplicate, type the surviving account's e-mail or id and a reason. A preview comes first."""
        reason = action_reason(self, request)
        if reason is None:
            return
        if queryset.count() != 1:
            self.message_user(request, _("Select exactly one duplicate account."), level=messages.ERROR)
            return
        source = queryset.first()
        target = admin_merge.resolve_target(request.POST.get("merge_into", ""))
        try:
            admin_merge.check_pair(source, target)
        except admin_merge.MergeRefused as exc:
            self.message_user(request, str(exc), level=messages.ERROR)
            return
        if not self._may_change(request, source):
            return
        if request.POST.get("usam_merge_confirmed") != "1":
            data = [(k, v) for k in request.POST for v in request.POST.getlist(k) if k != "csrfmiddlewaretoken"]
            return render(request, "admin/accounts/merge_preview.html", {
                **self.admin_site.each_context(request), "title": _("Merge preview"), "source": source,
                "target": target, "plan": admin_merge.preview(source, target), "fields": data,
                "post_url": request.get_full_path(), "back_url": request.get_full_path()})
        submit_for_approval(
            request, admin_merge.ACTION,
            {"source_id": source.pk, "target_id": target.pk, "reason": reason},
            f"Merge {source.email} into {target.email}: {reason}")

    actions = [
        "suspend_users", "reactivate_users", "send_password_reset", "add_note",
        "verify_email", "unverify_email", "merge_into",
        "make_admin", "ban_users", "restore_users",
    ]


def _revoke_sessions(u):
    from apps.core.admin_user_views import _revoke_sessions as revoke

    revoke(u)


# ============================================================================
# GDPR Compliance Admin (Phase G4)
# ============================================================================


@admin.register(DataExportRequest)
class DataExportRequestAdmin(ModelAdmin):
    """
    Admin interface for GDPR data export requests.
    Article 15 - Right to Access
    """
    list_display = [
        "user_email",
        "status_badge",
        "file_size_mb",
        "requested_at",
        "completed_at",
        "expires_at",
    ]
    list_filter = ["status", "requested_at", "completed_at"]
    search_fields = ["user__email", "ip_address"]
    readonly_fields = [
        "id", "user", "file_path", "file_size_bytes",
        "requested_at", "completed_at", "expires_at", "ip_address"
    ]

    fieldsets = (
        ("Request Info", {
            "fields": ("id", "user", "status", "ip_address")
        }),
        ("Export File", {
            "fields": ("file_path", "file_size_bytes", "expires_at")
        }),
        ("Timestamps", {
            "fields": ("requested_at", "completed_at")
        }),
        ("Error Details", {
            "fields": ("error_message",),
            "classes": ("collapse",)
        }),
    )

    @display(description="User", ordering="user__email")
    def user_email(self, obj):
        return obj.user.email

    @display(
        description="Status",
        label={
            "pending": "gray",
            "processing": "blue",
            "completed": "green",
            "failed": "red",
            "expired": "gray",
        }
    )
    def status_badge(self, obj):
        return obj.get_status_display()

    @display(description="File Size")
    def file_size_mb(self, obj):
        if obj.file_size_bytes > 0:
            return f"{obj.file_size_bytes / 1024 / 1024:.2f} MB"
        return "-"

    def has_add_permission(self, request):
        """Prevent manual creation - only via API"""
        return False

    def has_delete_permission(self, request, obj=None):
        """Allow deletion of expired exports"""
        return True


@admin.register(AccountDeletionRequest)
class AccountDeletionRequestAdmin(ModelAdmin):
    """
    Admin interface for GDPR account deletion requests.
    Article 17 - Right to Erasure
    """
    list_display = [
        "user_email",
        "status_badge",
        "requested_at",
        "scheduled_for",
        "days_remaining",
        "completed_at",
    ]
    list_filter = ["status", "requested_at", "scheduled_for"]
    search_fields = ["user__email", "reason", "ip_address"]
    readonly_fields = [
        "id", "user", "requested_at", "scheduled_for",
        "completed_at", "ip_address"
    ]

    fieldsets = (
        ("Request Info", {
            "fields": ("id", "user", "status", "reason", "ip_address")
        }),
        ("Schedule", {
            "fields": ("requested_at", "scheduled_for", "completed_at")
        }),
        ("Error Details", {
            "fields": ("error_message",),
            "classes": ("collapse",)
        }),
    )

    @display(description="User", ordering="user__email")
    def user_email(self, obj):
        return obj.user.email

    @display(
        description="Status",
        label={
            "pending": "yellow",
            "cancelled": "gray",
            "processing": "blue",
            "completed": "green",
            "failed": "red",
        }
    )
    def status_badge(self, obj):
        return obj.get_status_display()

    @display(description="Days Until Deletion")
    def days_remaining(self, obj):
        if obj.status == "pending":
            from django.utils import timezone
            delta = obj.scheduled_for - timezone.now()
            days = delta.days
            if days > 0:
                return f"{days} days"
            else:
                return "Due now"
        return "-"

    def has_add_permission(self, request):
        """Prevent manual creation - only via API"""
        return False

    def has_delete_permission(self, request, obj=None):
        """Prevent deletion - audit trail required"""
        return False
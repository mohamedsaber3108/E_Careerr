"""
Notification admin: preferences, in-app notifications, batches, and the campaign tools.

Campaign templates follow the same rules as the old console (`campaigns.clean_template`). A send is a record of
what went out, so sends and deliveries are read-only; a running send can only be stopped, through the service.
"""

from django import forms
from django.contrib import admin, messages
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin
from unfold.decorators import display

from . import campaigns
from .models import (
    CampaignDelivery,
    CampaignSend,
    CampaignTemplate,
    NotificationBatch,
    NotificationPreference,
    UserNotification,
)


@admin.register(NotificationPreference)
class NotificationPreferenceAdmin(ModelAdmin):
    """Admin for NotificationPreference model."""

    list_display = ['user', 'alert_frequency', 'email_enabled', 'push_enabled', 'in_app_enabled', 'created_at']
    list_filter = ['alert_frequency', 'email_enabled', 'push_enabled', 'in_app_enabled', 'quiet_hours_enabled',
                   'created_at']
    list_select_related = ['user']
    date_hierarchy = 'created_at'
    search_fields = ['user__email']
    ordering = ['-created_at']
    readonly_fields = ['created_at', 'updated_at']
    raw_id_fields = ['user']


@admin.register(UserNotification)
class UserNotificationAdmin(ModelAdmin):
    """Admin for UserNotification model."""

    list_display = ['title', 'user', 'notification_type', 'status', 'priority', 'sent_at']
    list_filter = ['notification_type', 'status', 'priority', 'sent_at']
    list_select_related = ['user']
    date_hierarchy = 'sent_at'
    search_fields = ['title', 'message', 'user__email']
    ordering = ['-sent_at']
    readonly_fields = ['sent_at', 'read_at']
    raw_id_fields = ['user']


@admin.register(NotificationBatch)
class NotificationBatchAdmin(ModelAdmin):
    """Admin for NotificationBatch model."""

    list_display = ['batch_type', 'status', 'total_notifications', 'sent_count', 'failed_count', 'started_at']
    list_filter = ['batch_type', 'status', 'started_at']
    date_hierarchy = 'started_at'
    search_fields = ['error_message']
    ordering = ['-started_at']
    readonly_fields = ['started_at', 'completed_at']


class CampaignTemplateForm(forms.ModelForm):
    class Meta:
        model = CampaignTemplate
        fields = ("name", "kind", "subject_en", "body_en", "subject_ar", "body_ar")

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        try:
            data.update(campaigns.clean_template(data))
        except campaigns.CampaignError as exc:
            raise forms.ValidationError(_("Required or invalid: %(field)s") % {"field": exc.field or exc.code})
        return data


@admin.register(CampaignTemplate)
class CampaignTemplateAdmin(ModelAdmin):
    """Staff-written message in English and Arabic. Marketing templates need consent and carry an unsubscribe link."""

    form = CampaignTemplateForm
    list_display = ['name', 'kind', 'subject_en', 'subject_ar', 'send_count', 'created_by', 'updated_at']
    list_filter = ['kind', 'created_at']
    list_select_related = ['created_by']
    date_hierarchy = 'created_at'
    search_fields = ['name', 'subject_en', 'subject_ar']
    ordering = ['name']
    readonly_fields = ['created_by', 'created_at', 'updated_at']

    @display(description=_("Sends"))
    def send_count(self, obj):
        return obj.sends.count()

    def save_model(self, request, obj, form, change):
        if not change and obj.created_by_id is None:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.sends.exists():
            return False  # a template that was sent stays, as in the old console
        return super().has_delete_permission(request, obj)


@admin.register(CampaignSend)
class CampaignSendAdmin(ModelAdmin):
    """One send of a template to a saved segment. Read-only; a running send can be stopped."""

    list_display = ['id', 'template', 'kind', 'status', 'audience_size', 'created_by', 'created_at']
    list_filter = ['status', 'kind', 'created_at']
    list_select_related = ['template', 'created_by']
    date_hierarchy = 'created_at'
    search_fields = ['template__name', 'created_by__email']
    ordering = ['-created_at']
    actions = ['stop_sends']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description=_("Stop running sends"), permissions=['view'])
    def stop_sends(self, request, queryset):
        # Stopping is a change, so it needs the manage code even though the model is read-only.
        from apps.core.admin_upgrade import _role_ok

        if not _role_ok(request, self._codes()[1]):
            self.message_user(request, _("You do not have permission to stop a send."), level=messages.ERROR)
            return
        n = 0
        for send in queryset.filter(status="running"):
            campaigns.stop_send(send)
            n += 1
        self.message_user(request, _("%(n)d send(s) stopped.") % {"n": n})


@admin.register(CampaignDelivery)
class CampaignDeliveryAdmin(ModelAdmin):
    """The frozen audience of a send, one row per person. Read-only."""

    list_display = ['send', 'user', 'status', 'reason', 'sent_at']
    list_filter = ['status', 'reason', 'sent_at']
    list_select_related = ['send', 'user']
    date_hierarchy = 'sent_at'
    search_fields = ['user__email', 'send__template__name']
    ordering = ['-id']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

"""
Admin configuration for events app.

EventLog is the tracking record (spec 08 requirement 2). It is read-only: nobody adds, edits or deletes events.
Filter by event name and by schema version. The version is read from the event's data (`version` or
`schema_version`); events written before versioning have none and show as "unversioned".
"""

from django.contrib import admin
from django.db.models import Q
from django.urls import reverse
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin
from unfold.contrib.filters.admin import RangeDateTimeFilter

from .models import EventLog

VERSION_KEYS = ("version", "schema_version")


class EventNameFilter(admin.SimpleListFilter):
    title = _("event name")
    parameter_name = "event_name"

    def lookups(self, request, model_admin):
        names = EventLog.objects.order_by("event_type").values_list("event_type", flat=True).distinct()[:200]
        return [(n, n) for n in names]

    def queryset(self, request, queryset):
        return queryset.filter(event_type=self.value()) if self.value() else queryset


class EventVersionFilter(admin.SimpleListFilter):
    title = _("event version")
    parameter_name = "event_version"

    def lookups(self, request, model_admin):
        seen = set()
        for key in VERSION_KEYS:
            seen.update(
                str(v) for v in EventLog.objects.exclude(**{f"data__{key}__isnull": True})
                .order_by().values_list(f"data__{key}", flat=True).distinct()[:50] if v not in (None, "")
            )
        return [("none", _("Unversioned"))] + [(v, v) for v in sorted(seen)]

    def queryset(self, request, queryset):
        v = self.value()
        if not v:
            return queryset
        if v == "none":
            return queryset.filter(Q(data__version__isnull=True) & Q(data__schema_version__isnull=True))
        return queryset.filter(Q(data__version=v) | Q(data__schema_version=v)
                               | Q(data__version=_as_number(v)) | Q(data__schema_version=_as_number(v)))


def _as_number(v: str):
    try:
        return int(v)
    except ValueError:
        try:
            return float(v)
        except ValueError:
            return v


@admin.register(EventLog)
class EventLogAdmin(ModelAdmin):
    """Admin for EventLog model."""

    list_display = [
        'event_type',
        'category',
        'user_link',
        'target_type',
        'target_id',
        'created_at',
    ]

    list_filter = [
        EventNameFilter,
        EventVersionFilter,
        'category',
        'target_type',
        ('created_at', RangeDateTimeFilter),
    ]
    list_select_related = ['user']
    ordering = ['-created_at']

    search_fields = [
        'event_type',
        'target_id',
        'user__email',
    ]

    readonly_fields = [
        'event_type',
        'category',
        'user',
        'target_type',
        'target_id',
        'data',
        'session_id',
        'ip_address',
        'user_agent',
        'created_at',
    ]

    date_hierarchy = 'created_at'

    @admin.display(description=_('User'), ordering='user__email')
    def user_link(self, obj):
        """Create a link to the user admin page."""
        if obj.user:
            from django.urls import NoReverseMatch, reverse

            label = obj.user.email or obj.user.username
            meta = type(obj.user)._meta
            try:
                url = reverse(f"admin:{meta.app_label}_{meta.model_name}_change", args=[obj.user.pk])
            except NoReverseMatch:
                return label
            return format_html('<a href="{}">{}</a>', url, label)
        return '-'

    def has_add_permission(self, request):
        """Disable adding new events."""
        return False

    def has_change_permission(self, request, obj=None):
        """Disable editing events."""
        return False

    def has_delete_permission(self, request, obj=None):
        """Disable deleting events."""
        return False

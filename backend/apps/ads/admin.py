"""Django admin for ads (FT-17): the whole control surface. The admin decides where, how dense, which creative and when.

* Placements: one row per allowed place. Switch it on, set the most ads per view and the share of page views.
* Creatives: write the ad in Arabic and English, upload the picture, set the advertiser's page, the places and dates.
  An ad only shows once an admin approves it with the "Approve and activate" action (draft ads never show).
* Stats: counts only, read only.
Each change leaves an audit row with the fields before and after (apps/core/audit.py).
"""
from django.contrib import admin, messages
from django.db import transaction
from django.utils import timezone
from django.utils.html import format_html
from unfold.admin import ModelAdmin

from apps.ads.models import AdCreative, AdDailyStat, AdPlacement


def _json(value):
    return value if isinstance(value, (bool, int, float, str, list, dict, type(None))) else str(value)


class _AuditedAdmin(ModelAdmin):
    audit_action = "ads.change"

    def save_model(self, request, obj, form, change):
        from apps.core.audit import record_strict

        old = type(obj).objects.filter(pk=obj.pk).first() if change else None
        with transaction.atomic():
            super().save_model(request, obj, form, change)
            fields = [f for f in form.changed_data if f != "image"
                      and (old is None or _json(getattr(old, f, None)) != _json(getattr(obj, f, None)))]
            if "image" in form.changed_data:
                fields.append("image")
            if fields:
                record_strict(
                    request=request, action=f"{self.audit_action}.{'update' if change else 'create'}",
                    target=f"{type(obj).__name__.lower()}:{obj.pk}", result="allowed",
                    before={f: _json(getattr(old, f, None)) for f in fields} if old else {},
                    after={f: _json(getattr(obj, f, None)) for f in fields})


@admin.register(AdPlacement)
class AdPlacementAdmin(_AuditedAdmin):
    audit_action = "ads.placement"
    list_display = ["surface", "enabled", "max_per_view", "share_percent", "updated_at"]
    list_editable = ["enabled", "max_per_view", "share_percent"]
    readonly_fields = ["surface", "updated_at", "updated_by"]
    ordering = ["surface"]

    def has_add_permission(self, request):
        return False  # one row per allowed place, created by the migration

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)

    def save_formset(self, request, form, formset, change):  # list_editable saves go through here
        for instance in formset.save(commit=False):
            instance.updated_by = request.user
            self.save_model(request, instance, form, True)


@admin.register(AdCreative)
class AdCreativeAdmin(_AuditedAdmin):
    audit_action = "ads.creative"
    list_display = ["advertiser_name", "title_en", "status", "language", "places", "weight", "starts_at", "ends_at",
                    "picture", "approved_by"]
    list_filter = ["status", "language"]
    search_fields = ["advertiser_name", "title_en", "title_ar"]
    readonly_fields = ["approved_by", "approved_at", "created_by", "created_at", "updated_at", "preview"]
    actions = ["approve_and_activate", "pause", "end"]
    fieldsets = [
        ("Advertiser", {"fields": ["advertiser_name", "target_url", "language"]}),
        ("English", {"fields": ["title_en", "body_en", "cta_en", "image_alt_en"]}),
        ("Arabic", {"fields": ["title_ar", "body_ar", "cta_ar", "image_alt_ar"]}),
        ("Picture", {"fields": ["image", "preview"]}),
        ("Where and when", {"fields": ["surfaces", "weight", "starts_at", "ends_at", "status"]}),
        ("Approval", {"fields": ["approved_by", "approved_at", "created_by", "created_at", "updated_at"]}),
    ]

    @admin.display(description="Places")
    def places(self, obj):
        return ", ".join(obj.surfaces or []) or "-"

    @admin.display(description="Picture", boolean=True)
    def picture(self, obj):
        return bool(obj.image)

    @admin.display(description="Preview")
    def preview(self, obj):
        return format_html('<img src="{}" alt="" style="max-width:240px;max-height:160px">', obj.image.url) if obj.image else "-"

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    def _set_status(self, request, queryset, status, text):
        from apps.core.audit import record_strict

        with transaction.atomic():
            for obj in queryset:
                before = obj.status
                obj.status = status
                if status == AdCreative.ACTIVE:
                    obj.approved_by, obj.approved_at = request.user, timezone.now()
                try:
                    obj.full_clean()
                except Exception as exc:  # a creative that is not complete cannot be approved
                    messages.error(request, f"{obj}: {exc}")
                    continue
                obj.save()
                record_strict(request=request, action="ads.creative.status", target=f"adcreative:{obj.pk}",
                              result="allowed", before={"status": before}, after={"status": status})
        messages.success(request, text)

    @admin.action(description="Approve and activate (the ad starts to show where placements are on)")
    def approve_and_activate(self, request, queryset):
        self._set_status(request, queryset, AdCreative.ACTIVE, "Approved. Active ads show only where a placement is on and the master switch `ads` is on.")

    @admin.action(description="Pause")
    def pause(self, request, queryset):
        self._set_status(request, queryset, AdCreative.PAUSED, "Paused.")

    @admin.action(description="End")
    def end(self, request, queryset):
        self._set_status(request, queryset, AdCreative.ENDED, "Ended.")


@admin.register(AdDailyStat)
class AdDailyStatAdmin(ModelAdmin):
    list_display = ["day", "creative", "surface", "impressions", "clicks"]
    list_filter = ["day", "surface"]
    ordering = ["-day"]

    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in self.model._meta.fields]

    def has_add_permission(self, request, *args):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

"""Django admin for analytics (spec 08 requirements 4 and 5).

Segments and saved reports are edited here with the same checks the old API used (segments.compile_definition,
reports.MAX_RECIPIENTS). Win-back drafts, targets and daily picks are read-only lists; the actions on them
(detect, draft, edit, submit, approve) live on the win-back page in admin_pages.py and go through apps/analytics/winback.py
and the approvals queue.
"""
from __future__ import annotations

import json

from django import forms
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin
from unfold.decorators import display

from apps.analytics import dashboards, dictionary, segments
from apps.analytics.models import (DailyPick, DailyPlanItem, MonthlyReport, SavedReport, Segment, WinbackDraft,
                                   WinbackTarget)
from apps.analytics.reports import MAX_RECIPIENTS
from apps.core import rbac


# ── segments ──────────────────────────────────────────────────────────────────
def parse_rules(text: str) -> list[dict]:
    """One rule per line: `field op value`. The value is JSON (true, 30, {"name": "x"}) or plain text (jobseeker)."""
    rules = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 2)
        if len(parts) < 3:
            raise forms.ValidationError(_("Write each rule as: field op value. Line: %(line)s") % {"line": line})
        field, op, raw = parts
        try:
            value = json.loads(raw)
        except ValueError:
            value = raw
        rules.append({"field": field, "op": op, "value": value})
    return rules


def rules_text(rules) -> str:
    return "\n".join(f'{r.get("field")} {r.get("op")} {json.dumps(r.get("value"), ensure_ascii=False)}'
                     for r in (rules or []))


class SegmentForm(forms.ModelForm):
    match = forms.ChoiceField(label=_("Match"), choices=[("all", _("All rules (AND)")), ("any", _("Any rule (OR)"))])
    rules = forms.CharField(label=_("Rules"), widget=forms.Textarea(attrs={"rows": 6, "dir": "ltr"}),
                            help_text=_("One per line: field op value. Example: signed_up within 30"))
    exclude = forms.CharField(label=_("Exclusions"), required=False, widget=forms.Textarea(attrs={"rows": 3, "dir": "ltr"}),
                              help_text=_("People matching these rules are removed from the result."))

    class Meta:
        model = Segment
        fields = ["name", "description", "refresh_schedule"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        d = self.instance.definition if self.instance.pk else {}
        self.initial.setdefault("match", d.get("match", "all"))
        self.initial.setdefault("rules", rules_text(d.get("rules")))
        self.initial.setdefault("exclude", rules_text(d.get("exclude")))

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        definition = {"match": data["match"], "rules": parse_rules(data["rules"]),
                      "exclude": parse_rules(data.get("exclude"))}
        try:
            segments.compile_definition(definition)
        except segments.SegmentError as exc:
            raise forms.ValidationError(_("The rules are not valid (%(code)s, %(field)s).") %
                                        {"code": exc.code, "field": exc.field or "-"})
        self.definition = definition
        self.instance.definition = definition
        return data


@admin.register(Segment)
class SegmentAdmin(ModelAdmin):
    form = SegmentForm
    list_display = ["name", "description", "rule_count", "audience", "refresh_schedule", "last_refreshed_at", "updated_at"]
    search_fields = ["name", "description"]
    ordering = ["name"]
    date_hierarchy = "created_at"

    @display(description=_("Rules"))
    def rule_count(self, obj):
        d = obj.definition or {}
        return f"{len(d.get('rules') or [])} + {len(d.get('exclude') or [])}"

    @display(description=_("Audience now"))
    def audience(self, obj):
        try:
            res = segments.preview(obj.definition, cache_key=f"{obj.pk}:{int(obj.updated_at.timestamp())}")
        except segments.SegmentError:
            return "-"
        return res["count"]

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


# ── saved reports ─────────────────────────────────────────────────────────────
class SavedReportForm(forms.ModelForm):
    dashboards = forms.MultipleChoiceField(label=_("Dashboards"), choices=[(d, d) for d in dictionary.DASHBOARDS])
    recipients = forms.CharField(label=_("Recipients (staff user ids, comma separated)"), required=False,
                                 help_text=_("Each must still hold the reports.view role when the report is sent."))

    class Meta:
        model = SavedReport
        fields = ["name", "dashboards", "days", "segment", "schedule", "formats", "recipients", "enabled"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.initial["recipients"] = ", ".join(str(i) for i in self.instance.recipients or [])

    def clean_days(self):
        return dashboards.clamp_days(self.cleaned_data["days"])

    def clean_recipients(self):
        raw = self.cleaned_data.get("recipients") or ""
        try:
            ids = [int(x) for x in raw.replace(";", ",").split(",") if x.strip()]
        except ValueError:
            raise forms.ValidationError(_("Recipients must be user ids."))
        if len(ids) > MAX_RECIPIENTS:
            raise forms.ValidationError(_("At most %(n)s recipients.") % {"n": MAX_RECIPIENTS})
        for u in get_user_model().objects.filter(pk__in=ids):
            if not rbac.has_admin_permission(u, "reports.view"):
                raise forms.ValidationError(_("A recipient cannot read reports."))
        return ids


@admin.register(SavedReport)
class SavedReportAdmin(ModelAdmin):
    form = SavedReportForm
    list_display = ["name", "dashboards", "days", "schedule", "formats", "enabled", "last_sent_at", "last_status"]
    list_filter = ["schedule", "enabled", "formats"]
    search_fields = ["name"]
    readonly_fields = ["last_sent_at", "last_status", "created_by"]
    ordering = ["name"]
    actions = ["run_in_background"]

    @admin.action(description=_("Run now in the background (CSV)"))
    def run_in_background(self, request, queryset):
        """M4.4: a report run reads every dashboard in its list, so it runs as a background job."""
        from apps.core import admin_jobs

        job = None
        for report in queryset[:10]:
            job = admin_jobs.enqueue("report.run", {"report_id": report.pk, "format": "csv"}, request=request)
        if job is None:
            return None
        return admin_jobs.started(request, job)

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


# ── win-back and daily picks: read-only lists ─────────────────────────────────
class ReadOnlyAdmin(ModelAdmin):
    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in self.model._meta.fields]

    def has_add_permission(self, request, *args):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(WinbackDraft)
class WinbackDraftAdmin(ReadOnlyAdmin):
    list_display = ["id", "kind", "status", "audience_size", "holdout_share", "created_by", "created_at", "open"]
    list_filter = ["kind", "status"]
    search_fields = ["subject_en", "subject_ar"]
    date_hierarchy = "created_at"
    ordering = ["-created_at"]

    @display(description=_("Page"))
    def open(self, obj):
        from django.urls import reverse

        return format_html('<a href="{}">{}</a>', reverse("admin:analytics_winback_draft", args=[obj.pk]), _("Open"))


@admin.register(WinbackTarget)
class WinbackTargetAdmin(ReadOnlyAdmin):
    list_display = ["draft", "user", "group", "status", "reason", "sent_at"]
    list_filter = ["group", "status", "draft__kind"]
    search_fields = ["user__email"]
    list_select_related = ["draft", "user"]
    ordering = ["-id"]


@admin.register(DailyPick)
class DailyPickAdmin(ReadOnlyAdmin):
    list_display = ["day", "user", "job", "score", "created_at"]
    list_filter = ["day"]
    search_fields = ["user__email", "job__title"]
    list_select_related = ["user", "job"]
    date_hierarchy = "day"
    ordering = ["-day", "-score"]


@admin.register(DailyPlanItem)
class DailyPlanItemAdmin(ReadOnlyAdmin):
    """Spec 14 E2: what each user was planned for a day. Read only; the plan is rebuilt by the system."""
    list_display = ["day", "position", "user", "job", "score", "cv_basis", "created_at"]
    list_filter = ["day", "cv_basis"]
    search_fields = ["user__email", "job__title"]
    list_select_related = ["user", "job"]
    date_hierarchy = "day"
    ordering = ["-day", "position"]


@admin.register(MonthlyReport)
class MonthlyReportAdmin(ReadOnlyAdmin):
    """FT-18: the monthly self-development report built for each user. Read only; the system builds it."""
    list_display = ["period_end", "user", "emailed_at", "created_at"]
    list_filter = ["period_end"]
    search_fields = ["user__email"]
    list_select_related = ["user"]
    ordering = ["-period_end"]


from . import admin_pages  # noqa: E402,F401  (registers the dashboards, builder and win-back pages)

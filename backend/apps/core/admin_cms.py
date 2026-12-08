"""Django admin: CMS (blocks, versions, preview, schedule, rollback), redirects and the media library.

Spec 04 requirement 4 and master spec sections 7 and 10. Every rule lives in apps/core/cms.py and
apps/core/redirects.py; this module only gives them screens.

Content block conventions (page / key):
  any page / <section>     landing sections            {"title": "...", "body": "...", "cta_url": "/jobs"}
  home / banner-*          banners                     {"text": "...", "link": "/pricing"}
  home / featured-jobs     featured jobs               {"items": [{"title": "...", "href": "/jobs/..."}]}
  home / featured-companies featured companies         {"items": [{"name": "...", "href": "/companies/..."}]}
  site / footer-links      footer links                {"links": [{"label": "...", "href": "/about"}]}
  <page> / seo             SEO meta for the page       {"title": "...", "description": "...", "image_url": "..."}

Publish and rollback need `content.publish` and a fresh two-step code (as the old API did).
Import line for apps/core/admin.py (Lead): `from . import admin_cms  # noqa: F401`
"""
from __future__ import annotations

import json

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin
from unfold.decorators import display

from apps.accounts import mfa
from apps.core import cms, redirects
from apps.core.admin_gates import gate_page, gated, table_probe
from apps.core.admin_upgrade import _role_ok, register_admin_view, register_page
from apps.core.audit import AuditWriteFailed, record_strict
from apps.core.models import Media
from apps.core.models_cms import CmsBlock, CmsVersion


# ── helpers ───────────────────────────────────────────────────────────────────
def _json_field(text: str, name: str) -> dict:
    text = (text or "").strip()
    if not text:
        return {}
    try:
        value = json.loads(text)
    except ValueError:
        raise cms.CmsError(_("%(field)s is not valid JSON.") % {"field": name}, "validation_error", name)
    return value


def _pretty(value) -> str:
    return json.dumps(value or {}, ensure_ascii=False, indent=2)


def step_up_ok(request) -> bool:
    """True when the staff member has a fresh step-up window, or just gave a valid code in `step_up_code`."""
    if not mfa.mfa_required_setting():
        return True
    device = mfa.get_device(request.user)
    if device is None or not device.confirmed:
        return False
    if device.stepup_until and device.stepup_until > timezone.now():
        return True
    code = (request.POST.get("step_up_code") or "").strip()
    if not code:
        return False
    if not mfa.verify_code(device, code, request=request, context="step_up").ok:
        return False
    device.refresh_from_db()
    mfa.open_step_up(device)
    return True


def _schedule(raw: str):
    raw = (raw or "").strip()
    if not raw:
        return None
    when = parse_datetime(raw)
    if when is None:
        raise cms.CmsError(_("Use a valid date and time."), "validation_error", "publish_at")
    if timezone.is_naive(when):
        when = timezone.make_aware(when)
    return when


# ── content blocks ────────────────────────────────────────────────────────────
class CmsBlockForm(forms.ModelForm):
    content_en = forms.CharField(label=_("English content (JSON)"), required=False, widget=forms.Textarea(
        attrs={"rows": 8, "dir": "ltr"}), help_text=_("A JSON object. Links must be safe (no javascript:, no open redirects)."))
    content_ar = forms.CharField(label=_("Arabic content (JSON)"), required=False, widget=forms.Textarea(
        attrs={"rows": 8, "dir": "ltr"}))
    note = forms.CharField(label=_("Note"), required=False, max_length=300)

    class Meta:
        model = CmsBlock
        fields = ["page", "key", "title"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:  # content of an existing block is edited in the editor, as new versions
            for name in ("content_en", "content_ar", "note"):
                del self.fields[name]

    def clean_page(self):
        try:
            return cms.validate_slug(self.cleaned_data["page"], "page")
        except cms.CmsError as exc:
            raise forms.ValidationError(exc.message)

    def clean_key(self):
        try:
            return cms.validate_slug(self.cleaned_data["key"], "key")
        except cms.CmsError as exc:
            raise forms.ValidationError(exc.message)

    def clean(self):
        data = super().clean()
        if self.instance.pk:
            return data
        try:
            en = cms.validate_content(_json_field(data.get("content_en"), "content_en"), "en")
            ar = cms.validate_content(_json_field(data.get("content_ar"), "content_ar"), "ar")
        except cms.CmsError as exc:
            raise forms.ValidationError(exc.message)
        if not en and not ar:
            raise forms.ValidationError(_("Add content in at least one language."))
        self.cleaned_en, self.cleaned_ar = en, ar
        return data


# Gate (spec 01 req 1.2). Old registry: flag cms_console, OFF by default; probe = the blocks table.
CMS_GATE = {"flag": "cms_console", "flag_default": False, "probe": table_probe("core.CmsBlock", "core.CmsVersion")}
register_admin_view, register_page = gated(register_admin_view, register_page, **CMS_GATE)


@admin.register(CmsBlock)
class CmsBlockAdmin(ModelAdmin):
    form = CmsBlockForm
    list_display = ["page", "key", "title", "live", "latest", "updated_at", "editor_link"]
    list_filter = ["page"]
    search_fields = ["page", "key", "title"]
    ordering = ["page", "key"]
    readonly_fields = ["created_by"]

    def get_fields(self, request, obj=None):
        fields = super().get_fields(request, obj)
        if obj is not None:  # the form drops these for an existing block (content is edited as versions)
            fields = [f for f in fields if f not in ("content_en", "content_ar", "note")]
        return fields

    def get_urls(self):
        return [path("<uuid:block_uuid>/editor/", self.admin_site.admin_view(gate_page(code="content.review", **CMS_GATE)(self.editor)),
                     name="core_cmsblock_editor")] + super().get_urls()

    @display(description=_("Live version"))
    def live(self, obj):
        v = cms.live_version(obj)
        return f"v{v.number}" if v else "-"

    @display(description=_("Latest"), label={"draft": "warning", "in_review": "warning", "approved": "info",
                                                      "rejected": "danger", "published": "success", "archived": "info"})
    def latest(self, obj):
        v = obj.versions.first()
        return (v.status, f"v{v.number} {v.get_status_display()}") if v else ("draft", "-")

    @display(description=_("Content"))
    def editor_link(self, obj):
        return format_html('<a href="{}">{}</a>', reverse("admin:core_cmsblock_editor", args=[obj.uuid]),
                           _("Open editor"))

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)
        if not change:
            v = cms.add_version(obj, user=request.user, content_en=form.cleaned_en, content_ar=form.cleaned_ar,
                                note=form.cleaned_data.get("note") or "")
            record_strict(request=request, action="cms.block_create", target=f"cms:{obj.page}/{obj.key}",
                          status_code=201, after={"version": v.number})

    def response_add(self, request, obj, post_url_continue=None):
        return HttpResponseRedirect(reverse("admin:core_cmsblock_editor", args=[obj.uuid]))

    # the editor: preview, new version, approve, schedule, publish, rollback
    def editor(self, request, block_uuid):
        if not _role_ok(request, "content.review"):
            raise PermissionDenied
        block = get_object_or_404(CmsBlock, uuid=block_uuid)
        here = reverse("admin:core_cmsblock_editor", args=[block.uuid])
        if request.method == "POST":
            self._handle(request, block)
            return HttpResponseRedirect(here)
        versions = list(block.versions.select_related("created_by", "approved_by", "published_by"))
        shown = None
        want = request.GET.get("v")
        if want and want.isdigit():
            shown = next((v for v in versions if v.number == int(want)), None)
        shown = shown or (cms.live_version(block) or (versions[0] if versions else None))
        latest = versions[0] if versions else None
        ctx = {
            **self.admin_site.each_context(request), "title": f"{block.page}/{block.key}", "block": block,
            "versions": versions, "shown": shown, "live": cms.live_version(block),
            "shown_en": _pretty(shown.content_en) if shown else "", "shown_ar": _pretty(shown.content_ar) if shown else "",
            "initial_en": _pretty((latest or shown).content_en) if versions else "{}",
            "initial_ar": _pretty((latest or shown).content_ar) if versions else "{}",
            "can_publish": _role_ok(request, "content.publish"), "step_up_needed": mfa.mfa_required_setting(),
            "list_url": reverse("admin:core_cmsblock_changelist"),
        }
        return TemplateResponse(request, "admin/core/cms_block.html", ctx)

    def _handle(self, request, block):
        action = request.POST.get("action", "")
        target = f"cms:{block.page}/{block.key}"
        try:
            if action in ("publish", "rollback"):
                if not _role_ok(request, "content.publish"):
                    raise PermissionDenied
                if not step_up_ok(request):
                    messages.error(request, _("Enter a current authenticator code to confirm this change."))
                    return
            if action in ("new_version", "approve", "submit", "reject", "archive", "unarchive") \
                    and not _role_ok(request, "content.review"):
                raise PermissionDenied
            with transaction.atomic():
                block = CmsBlock.objects.select_for_update().get(pk=block.pk)
                if action == "new_version":
                    v = cms.add_version(
                        block, user=request.user, content_en=_json_field(request.POST.get("content_en"), "content_en"),
                        content_ar=_json_field(request.POST.get("content_ar"), "content_ar"),
                        note=request.POST.get("note", ""), publish_at=_schedule(request.POST.get("publish_at")))
                    record_strict(request=request, action="cms.version_create", target=target, status_code=201,
                                  after={"version": v.number})
                    messages.success(request, _("Draft v%(n)s saved.") % {"n": v.number})
                elif action in ("submit", "reject", "archive", "unarchive"):
                    v = CmsVersion.objects.select_for_update().filter(block=block, number=request.POST.get("number")
                                                                      or 0).first()
                    if v is None:
                        raise cms.CmsError(_("Version not found."), "not_found")
                    before = {"status": v.status}
                    reason = request.POST.get("reason", "")[:500]
                    if "published" in (v.status, v.archived_from) and action in ("archive", "unarchive"):
                        # taking live content offline (or back online) is a publish-level change
                        if not _role_ok(request, "content.publish"):
                            raise PermissionDenied
                        if not step_up_ok(request):
                            messages.error(request, _("Enter a current authenticator code to confirm this change."))
                            return
                    if action == "submit":
                        cms.submit_for_review(v, request.user)
                    elif action == "reject":
                        cms.reject(v, request.user, reason)
                    elif action == "archive":
                        cms.archive(v, request.user)
                    else:
                        cms.restore_archived(v, request.user)
                    record_strict(request=request, action=f"cms.version_{action}", target=target, status_code=200,
                                  reason=reason, before=before, after={"version": v.number, "status": v.status})
                    messages.success(request, _("Version v%(n)s is now %(s)s.") % {"n": v.number, "s": v.status})
                elif action in ("approve", "publish"):
                    v = (CmsVersion.objects.select_for_update().filter(block=block, number=request.POST.get("number")
                         or 0).first())
                    if v is None:
                        raise cms.CmsError(_("Version not found."), "not_found")
                    before = {"status": v.status}
                    if action == "approve":
                        cms.approve(v, request.user)
                        name = "cms.version_approve"
                    else:
                        cms.publish(v, request.user, publish_at=_schedule(request.POST.get("publish_at")) or v.publish_at)
                        name = "cms.version_publish"
                    record_strict(request=request, action=name, target=target, status_code=200,
                                  reason=request.POST.get("reason", "")[:500], before=before,
                                  after={"version": v.number, "status": v.status, "ai_generated": v.ai_generated})
                    messages.success(request, _("Version v%(n)s is now %(s)s.") % {"n": v.number, "s": v.status})
                elif action == "rollback":
                    try:
                        number = int(request.POST.get("number"))
                    except (TypeError, ValueError):
                        raise cms.CmsError(_("Give the version number to restore."), "validation_error", "number")
                    v = cms.rollback(block, number, request.user)
                    record_strict(request=request, action="cms.rollback", target=target, status_code=200,
                                  reason=request.POST.get("reason", "")[:500],
                                  after={"restored": number, "new_version": v.number})
                    messages.success(request, _("Restored v%(old)s as v%(new)s.") % {"old": number, "new": v.number})
                else:
                    messages.error(request, _("Unknown action."))
        except cms.CmsError as exc:
            messages.error(request, str(exc.message))
        except AuditWriteFailed:
            messages.error(request, _("The change was not saved because the audit log is unavailable."))


# ── versions (history; read-only) ─────────────────────────────────────────────
@admin.register(CmsVersion)
class CmsVersionAdmin(ModelAdmin):
    list_display = ["block", "number", "status", "ai_generated", "publish_at", "created_by", "created_at"]
    list_filter = ["status", "ai_generated"]
    search_fields = ["block__page", "block__key", "note"]
    list_select_related = ["block", "created_by"]
    date_hierarchy = "created_at"
    ordering = ["-created_at"]

    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in self.model._meta.fields]

    def has_add_permission(self, request, *args):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# ── redirects ─────────────────────────────────────────────────────────────────
class RedirectForm(forms.ModelForm):
    class Meta:
        model = redirects.Redirect
        fields = ["source", "target", "status_code", "is_active", "note"]

    def clean(self):
        data = super().clean()
        try:
            data["source"] = redirects.clean_source(data.get("source"))
            data["target"] = redirects.clean_target(data.get("target"))
            data["status_code"] = redirects.clean_status(data.get("status_code"))
            if data.get("is_active", True):
                redirects.check_no_loop(data["source"], data["target"], exclude_id=self.instance.pk)
        except redirects.RedirectError as exc:
            raise forms.ValidationError({exc.field: exc.message} if exc.field in self.fields else exc.message)
        self.instance.source, self.instance.target = data["source"], data["target"]
        return data


@admin.register(redirects.Redirect)
class RedirectAdmin(ModelAdmin):
    form = RedirectForm
    list_display = ["source", "target", "status_code", "is_active", "updated_at"]
    list_filter = ["status_code", "is_active"]
    search_fields = ["source", "target", "note"]
    ordering = ["source"]

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


# ── media library ─────────────────────────────────────────────────────────────
class MediaForm(forms.ModelForm):
    class Meta:
        model = Media
        fields = ["file"]

    def clean_file(self):
        """Same rules as the old upload API: raster images and PDF only, real type checked, images re-encoded."""
        import os

        from apps.core.upload_security import UploadValidator, random_upload_name, sanitize_image

        file = self.cleaned_data["file"]
        if not hasattr(file, "read") or self.instance.pk:
            return file
        self.shown_name = "".join(ch for ch in os.path.basename(file.name or "")
                                  if ch.isprintable() and ch not in "\x00/\\")[:200] or "upload"
        ok, error = UploadValidator(allowed_extensions={".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf"}).validate(file)
        if not ok:
            raise forms.ValidationError(str(error))
        if file.name.lower().endswith(".pdf"):
            self.mime = "application/pdf"
            return file
        data, ext, error = sanitize_image(file)
        if error:
            raise forms.ValidationError(str(error))
        self.mime = {".png": "image/png", ".jpg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}[ext]
        return SimpleUploadedFile(random_upload_name(f"media{ext}"), data)


@admin.register(Media)
class MediaAdmin(ModelAdmin):
    form = MediaForm
    list_display = ["filename", "mime_type", "size", "uploaded_by", "created_at"]
    list_filter = ["mime_type"]
    search_fields = ["filename"]
    list_select_related = ["uploaded_by"]
    ordering = ["-created_at"]

    def get_readonly_fields(self, request, obj=None):
        return ["filename", "file", "size", "mime_type", "uploaded_by"] if obj else []

    def get_fields(self, request, obj=None):
        return ["filename", "file", "mime_type", "size", "uploaded_by"] if obj else ["file"]

    def save_model(self, request, obj, form, change):
        if not change:
            obj.filename, obj.mime_type = form.shown_name, form.mime
            obj.size, obj.uploaded_by = obj.file.size, request.user
        super().save_model(request, obj, form, change)


# ── content preview page ──────────────────────────────────────────────────────
def preview_page(request):
    """What visitors see now, per page and language, plus what is scheduled."""
    page = (request.GET.get("page") or "").strip().lower()
    pages = list(CmsBlock.objects.order_by("page").values_list("page", flat=True).distinct())
    live = {loc: cms.public_blocks(page, loc) for loc in cms.LOCALES} if page else {}
    now = timezone.now()
    scheduled = (CmsVersion.objects.filter(status=CmsVersion.PUBLISHED, publish_at__gt=now)
                 .select_related("block").order_by("publish_at"))
    if page:
        scheduled = scheduled.filter(block__page=page)
    ctx = {**admin.site.each_context(request), "title": _("Content preview"), "pages": pages, "page": page,
           "live_en": {k: _pretty(v) for k, v in live.get("en", {}).items()},
           "live_ar": {k: _pretty(v) for k, v in live.get("ar", {}).items()}, "scheduled": scheduled[:50],
           "blocks_url": reverse("admin:core_cmsblock_changelist")}
    return TemplateResponse(request, "admin/core/cms_preview.html", ctx)


register_admin_view("cms-preview/", preview_page, name="cms_preview", permission="content.review")
register_page("settings", title_en="Content preview", title_ar="معاينة المحتوى", icon="preview",
              url_name="admin:cms_preview", permission="content.review")


from . import admin_jobs  # noqa: E402,F401  (M4.4: registers the background job pages)

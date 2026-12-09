"""Email & Invitations Center pages inside /admin/ (all behind notifications.manage; credentials need email.config).

  /admin/email-center/                 overview
  /admin/email-center/settings/        providers (SES first, SMTP backup), credentials (write-only), test mail
  /admin/email-center/contacts/        add, paste, CSV/XLSX import with preview, saved user segments as audiences
  /admin/email-center/ai-writer/       brief -> AI draft template, explicit approval
  /admin/email-center/preview/<id>/    template preview in English or Arabic
  /admin/email-center/campaigns/       list and create; /campaigns/<id>/ dashboard, pause, resume, cancel
  /admin/email-center/invitations/     invite, resend, revoke
All the rules live in center_service.py. Every write leaves an audit row there (record_strict).
"""
from __future__ import annotations

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy as _l
from unfold.admin import ModelAdmin
from unfold.decorators import display

from apps.core.admin_upgrade import _role_ok, register_admin_view, register_page
from apps.core.audit import AuditWriteFailed
from apps.core.approvals import ApprovalError

from . import center_service as svc
from .models_center import (
    CenterCampaign, CenterInvitation, CenterRecipient, CenterTemplate, ContactImportBatch, EmailContact,
    EmailProviderConfig,
)

PERM = "notifications.manage"
CONFIG_PERM = "email.config"
T = "admin/emails/"


def _ctx(request, title, **extra):
    return {**admin.site.each_context(request), "title": title, **extra}


def _guard_post(request, fn, ok_message=None):
    """Run a write; show CenterError / ApprovalError text and never a stack trace. True when it worked."""
    try:
        result = fn()
    except (svc.CenterError, ApprovalError) as exc:
        messages.error(request, str(exc))
        return None
    except AuditWriteFailed:
        messages.error(request, _("The audit log is not writable, so nothing was changed."))
        return None
    if ok_message:
        messages.success(request, ok_message)
    return result if result is not None else True


# ── overview ─────────────────────────────────────────────────────────────────────────────────────────
def home_view(request):
    from django.db.models import Count

    by_status = {r["status"]: r["n"] for r in CenterCampaign.objects.values("status").annotate(n=Count("id"))}
    source = svc.providers()
    return render(request, T + "home.html", _ctx(
        request, _("Email and invitations center"),
        contacts=EmailContact.objects.filter(status=EmailContact.ACTIVE).count(),
        suppressed=_suppressed_count(),
        campaigns=[(label, by_status.get(key, 0)) for key, label in CenterCampaign.STATUSES],
        pending_invites=CenterInvitation.objects.filter(status=CenterInvitation.PENDING).count(),
        active_source=[(p.kind, p.source) for p in source],
        footer_ok=svc.legal_footer() is not None, links=_links()))


def _suppressed_count():
    from apps.outreach.models import OutreachSuppression

    return OutreachSuppression.objects.count()


def _links():
    n = lambda name: reverse(f"admin:{name}")  # noqa: E731
    return [(_("Sending settings"), n("email_center_settings")), (_("Contacts and audiences"), n("email_center_contacts")),
            (_("Templates"), reverse("admin:emails_centertemplate_changelist")), (_("AI writer"), n("email_center_ai")),
            (_("Campaigns"), n("email_center_campaigns")), (_("Invitations"), n("email_center_invitations")),
            (_("Suppression list"), reverse("admin:outreach_outreachsuppression_changelist"))]


# ── settings ─────────────────────────────────────────────────────────────────────────────────────────
def _step_up(request) -> bool:
    from apps.intelligence.admin_pages import _step_up_ok

    return _step_up_ok(request)


def settings_view(request):
    can_config = _role_ok(request, CONFIG_PERM)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "test":
            res = _guard_post(request, lambda: svc.send_test(request.user, request))
            if res:
                ok, kind, note = res
                (messages.success if ok else messages.error)(
                    request, _("Test email sent through %(p)s.") % {"p": kind} if ok
                    else _("Test email failed through %(p)s: %(n)s") % {"p": kind, "n": note})
        elif action == "save":
            if not can_config:
                raise PermissionDenied
            if not _step_up(request):
                messages.error(request, _("Confirm with your authenticator code to change sending credentials."))
            else:
                _guard_post(request, lambda: svc.save_provider(request.user, request.POST.get("kind", ""), {
                    k: request.POST.get(k, "") for k in (
                        "from_email", "from_name", "reply_to", "daily_cap", "priority", "ses_region", "smtp_host",
                        "smtp_port", "access_id", "secret")} | {
                    "is_active": request.POST.get("is_active") == "on",
                    "smtp_use_tls": request.POST.get("smtp_use_tls") == "on"}, request), _("Provider saved."))
        return redirect("admin:email_center_settings")
    rows = {c.kind: c for c in EmailProviderConfig.objects.all()}
    cards = []
    for kind, label in EmailProviderConfig.KINDS:
        c = rows.get(kind)
        cards.append({"kind": kind, "label": label, "cfg": c, "has_secret": bool(c and c.secret_last4),
                      "last4": c.secret_last4 if c else "", "tls": c.smtp_use_tls if c else True, "sent_today": svc.sent_today(kind)})
    provs = svc.providers()
    if not provs:
        source = _("None: no provider is switched on and no environment sender is set.")
    elif provs[0].source == "admin":
        source = _("Admin settings: %(order)s") % {"order": " > ".join(p.kind for p in provs)}
    else:
        source = _("Environment (server mail settings). It is used only because no provider is switched on here.")
    return render(request, T + "settings.html", _ctx(request, _("Email sending settings"), cards=cards,
                                                     source=source, can_config=can_config))


# ── contacts ─────────────────────────────────────────────────────────────────────────────────────────
def contacts_view(request):
    from apps.analytics import segments
    from apps.analytics.models import Segment

    if request.method == "POST":
        action, p = request.POST.get("action"), request.POST
        consent = p.get("consent") == "on"
        if action == "add":
            _guard_post(request, lambda: svc.add_contact(
                p.get("email", ""), name=p.get("name", ""), language=p.get("language", "en"), tags=p.get("tags", ""),
                source=p.get("source", ""), consent=consent, user=request.user, request=request), _("Contact added."))
        elif action in ("paste", "upload"):
            def build():
                if action == "paste":
                    rows, fname = svc.parse_paste(p.get("addresses", "")), ""
                else:
                    up = request.FILES.get("file")
                    if up is None:
                        raise svc.CenterError(_("Choose a file."))
                    rows, fname = svc.parse_file(up), up.name
                return svc.build_preview(rows, user=request.user, filename=fname, tags=svc._tags(p.get("tags", "")),
                                         source=p.get("source", ""), consent=consent)
            batch = _guard_post(request, build)
            if batch:
                return redirect(reverse("admin:email_center_contacts") + f"?batch={batch.pk}")
        elif action in ("commit", "discard"):
            batch = ContactImportBatch.objects.filter(pk=p.get("batch") or 0).first()
            if batch is None:
                messages.error(request, _("This import does not exist."))
            elif action == "commit":
                n = _guard_post(request, lambda: svc.commit_batch(batch, request.user, request))
                if n is not None:
                    messages.success(request, _("Contacts added: %(n)s.") % {"n": 0 if n is True else n})
            else:
                batch.status = ContactImportBatch.DISCARDED
                batch.save(update_fields=["status"])
                messages.success(request, _("Import discarded."))
        return redirect("admin:email_center_contacts")
    batch = ContactImportBatch.objects.filter(pk=request.GET.get("batch") or 0).first()
    seg_rows = []
    for s in Segment.objects.order_by("name")[:100]:
        try:
            seg_rows.append((s, segments.preview(s.definition, cache_key=str(s.pk))["count"]))
        except segments.SegmentError:
            seg_rows.append((s, None))
    tag_counts: dict[str, int] = {}
    for tags in EmailContact.objects.filter(status=EmailContact.ACTIVE).values_list("tags", flat=True):
        for t in tags or []:
            tag_counts[t] = tag_counts.get(t, 0) + 1
    return render(request, T + "contacts.html", _ctx(
        request, _("Contacts and audiences"), batch=batch, preview_rows=(batch.rows[:50] if batch else []),
        seg_rows=seg_rows, tag_counts=sorted(tag_counts.items()), total=EmailContact.objects.count(),
        recent=EmailContact.objects.order_by("-pk")[:20],
        contacts_url=reverse("admin:emails_emailcontact_changelist"),
        recent_batches=ContactImportBatch.objects.order_by("-pk")[:5]))


# ── AI writer ────────────────────────────────────────────────────────────────────────────────────────
def ai_view(request):
    if request.method == "POST":
        p = request.POST
        if p.get("action") == "generate":
            t = _guard_post(request, lambda: svc.ai_draft(request.user, p.get("brief", ""), p.get("language", "en"),
                                                           p.get("kind", ""), request),
                            _("Draft saved. It is labelled AI draft and is not sent until a person approves it."))
            if t:
                return redirect(reverse("admin:email_center_ai") + f"?open={t.pk}")
        elif p.get("action") == "approve":
            t = CenterTemplate.objects.filter(pk=p.get("template") or 0).first()
            if t is None:
                messages.error(request, _("This template does not exist."))
            else:
                _guard_post(request, lambda: svc.approve_template(t, request.user, p.get("note", ""), request),
                            _("Template approved."))
        return redirect("admin:email_center_ai")
    drafts = CenterTemplate.objects.filter(status=CenterTemplate.DRAFT).order_by("-pk")[:30]
    return render(request, T + "ai_writer.html", _ctx(
        request, _("AI writer"), drafts=drafts, kinds=CenterTemplate.KINDS, variables=svc.VARIABLES,
        open_id=request.GET.get("open", "")))


# ── template preview ─────────────────────────────────────────────────────────────────────────────────
def preview_view(request, pk):
    t = CenterTemplate.objects.filter(pk=pk).first()
    if t is None:
        raise Http404
    lang = "ar" if request.GET.get("lang") == "ar" else "en"
    return render(request, T + "preview.html", _ctx(
        request, _("Template preview"), t=t, view=svc.preview(t, lang), lang=lang,
        unknown=svc.unknown_variables(t.subject_en, t.subject_ar, t.body_en, t.body_ar),
        variables=svc.VARIABLES, edit_url=reverse("admin:emails_centertemplate_change", args=[t.pk])))


# ── campaigns ────────────────────────────────────────────────────────────────────────────────────────
def campaigns_view(request):
    from apps.analytics.models import Segment

    if request.method == "POST":
        p = request.POST
        when = None
        if p.get("scheduled_at"):
            when = parse_datetime(p["scheduled_at"])
            if when is not None and timezone.is_naive(when):
                when = timezone.make_aware(when)
            if when is None:
                messages.error(request, _("Use a valid date and time."))
                return redirect("admin:email_center_campaigns")
        c = _guard_post(request, lambda: svc.create_campaign(request.user, {**p.dict(), "scheduled_at": when}, request),
                        _("Campaign saved as a draft. Open it to check the audience and start it."))
        if c:
            return redirect("admin:email_center_campaign", pk=c.pk)
        return redirect("admin:email_center_campaigns")
    rows = svc.campaigns_with_stats(CenterCampaign.objects.select_related("template").order_by("-pk"), 50)
    return render(request, T + "campaigns.html", _ctx(
        request, _("Email campaigns"), rows=rows, templates=CenterTemplate.objects.filter(status=CenterTemplate.APPROVED),
        segments=Segment.objects.order_by("name")[:100], languages=CenterCampaign.LANG_CHOICES))


def campaign_view(request, pk):
    c = CenterCampaign.objects.select_related("template", "segment", "approval").filter(pk=pk).first()
    if c is None:
        raise Http404
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "launch":
            _guard_post(request, lambda: svc.launch(c, request.user, request.POST.get("confirm_count"), request),
                        _("Campaign started."))
        elif action in ("pause", "resume", "cancel"):
            _guard_post(request, lambda: svc.set_state(c, request.user, action, request), _("Campaign updated."))
        return redirect("admin:email_center_campaign", pk=c.pk)
    people = c.recipients.select_related("contact", "user").order_by("pk")
    state = request.GET.get("state")
    if state in dict(CenterRecipient.STATUSES):
        people = people.filter(status=state)
    st = svc.stats(c)
    preview_count, audience_cut = None, False
    if c.status == CenterCampaign.DRAFT:
        rows_now, audience_cut = svc.audience(c)
        preview_count = len(rows_now)
    return render(request, T + "campaign.html", _ctx(
        request, c.name, c=c, st=st, people=people[:200], preview_count=preview_count, audience_cut=audience_cut,
        max_audience=svc.MAX_AUDIENCE,
        threshold=svc.approval_threshold(), footer_ok=svc.legal_footer() is not None,
        approvals_url=reverse("admin:ops_approvals") if _role_ok(request, "approvals.decide") else ""))


# ── invitations ──────────────────────────────────────────────────────────────────────────────────────
def _delivery_message(request, out: str, *, again: bool) -> None:
    """Tell the person what really happened to the mail: sent, waiting, failed or skipped."""
    if out == "sent":
        messages.success(request, _("Invitation sent again.") if again else _("Invitation sent."))
    elif out in ("wait", "retry"):
        messages.warning(request, _("The invitation is saved but not sent yet: the daily limit is reached or the "
                                    "provider is busy. Use Resend later."))
    elif out == "skipped":
        messages.warning(request, _("The invitation is saved but was not sent: this address cannot receive email "
                                    "from us (suppressed or unsubscribed)."))
    else:
        messages.error(request, _("The invitation is saved but the email could not be sent. Check the sending "
                                  "settings and use Resend."))


def invitations_view(request):
    from apps.payments.models import Plan

    if request.method == "POST":
        p, action = request.POST, request.POST.get("action")
        inv = CenterInvitation.objects.filter(pk=p.get("invitation") or 0).first()
        if action == "invite":
            made = _guard_post(request, lambda: svc.create_invitation(
                request.user, email=p.get("email", ""), role=p.get("role", ""), plan_slug=p.get("plan", ""),
                language=p.get("language", "en"), name=p.get("name", ""), request=request))
            if made:
                _delivery_message(request, getattr(made, "delivery", ""), again=False)
        elif inv is None:
            messages.error(request, _("This invitation does not exist."))
        elif action == "resend":
            out = _guard_post(request, lambda: svc.resend_invitation(inv, request.user, request))
            if out:
                _delivery_message(request, out, again=True)
        elif action == "revoke":
            _guard_post(request, lambda: svc.revoke_invitation(inv, request.user, request), _("Invitation revoked."))
        return redirect("admin:email_center_invitations")
    rows = CenterInvitation.objects.select_related("recipient", "invited_by").order_by("-pk")
    status = request.GET.get("status")
    if status in dict(CenterInvitation.STATUSES):
        rows = rows.filter(status=status)
    shown = []
    for i in rows[:100]:
        shown.append((i, dict(CenterInvitation.STATUSES)[CenterInvitation.EXPIRED if i.is_expired else i.status]))
    return render(request, T + "invitations.html", _ctx(
        request, _("Invitations"), rows=shown, roles=CenterInvitation.ROLES, plans=Plan.objects.order_by("slug"),
        statuses=CenterInvitation.STATUSES))


# ── model admins (the standard list, search, export and audit come from the shared admin upgrade) ────────
@admin.register(EmailContact)
class EmailContactAdmin(ModelAdmin):
    list_display = ["email", "name", "language", "status_badge", "tag_list", "consent_given", "source", "created_at"]
    list_filter = ["status", "language", "consent_given"]
    search_fields = ["email", "name", "source"]
    ordering = ["-created_at"]
    date_hierarchy = "created_at"
    readonly_fields = ["created_by", "created_at", "unsubscribed_at", "consent_at"]
    list_per_page = 50

    @display(description=_l("Status"), label={"active": "success", "unsubscribed": "warning", "bounced": "danger",
                                             "complained": "danger"})
    def status_badge(self, obj):
        return obj.status

    @display(description=_l("Tags"))
    def tag_list(self, obj):
        return ", ".join(obj.tags or [])

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
            if obj.consent_given and not obj.consent_at:
                obj.consent_at = timezone.now()
        super().save_model(request, obj, form, change)


class CenterTemplateForm(forms.ModelForm):
    class Meta:
        model = CenterTemplate
        fields = ["name", "kind", "subject_en", "body_en", "subject_ar", "body_ar"]
        widgets = {"body_en": forms.Textarea(attrs={"rows": 8, "dir": "ltr"}),
                   "body_ar": forms.Textarea(attrs={"rows": 8, "dir": "rtl"})}
        help_texts = {"body_en": _l("Variables: {name} {first_name} {signup_link} {unsubscribe_link}"),
                      "body_ar": _l("Variables: {name} {first_name} {signup_link} {unsubscribe_link}")}

    def clean(self):
        data = super().clean()
        try:
            svc.check_variables(*(data.get(k, "") for k in ("subject_en", "body_en", "subject_ar", "body_ar")))
        except svc.CenterError as exc:
            raise forms.ValidationError(str(exc))
        if not ((data.get("subject_en") and data.get("body_en")) or (data.get("subject_ar") and data.get("body_ar"))):
            raise forms.ValidationError(_("Write a subject and a body in at least one language."))
        return data


@admin.register(CenterTemplate)
class CenterTemplateAdmin(ModelAdmin):
    form = CenterTemplateForm
    list_display = ["name", "kind", "status_badge", "ai_flag", "updated_at", "preview_links"]
    list_filter = ["kind", "status", "is_ai_draft"]
    search_fields = ["name", "subject_en", "subject_ar"]
    readonly_fields = ["status", "is_ai_draft", "ai_model", "ai_brief", "created_by", "approved_by", "approved_at",
                       "approval_note", "updated_at"]
    fieldsets = (
        (None, {"fields": ("name", "kind", "status", "is_ai_draft", "ai_model", "ai_brief")}),
        (_l("English"), {"fields": ("subject_en", "body_en")}),
        (_l("Arabic"), {"fields": ("subject_ar", "body_ar")}),
        (_l("Approval"), {"fields": ("created_by", "approved_by", "approved_at", "approval_note")}),
    )

    @display(description=_l("Status"), label={"approved": "success", "draft": "warning"})
    def status_badge(self, obj):
        return obj.status

    @display(description=_l("AI draft"), boolean=True)
    def ai_flag(self, obj):
        return obj.is_ai_draft

    @display(description=_l("Preview"))
    def preview_links(self, obj):
        from django.utils.html import format_html

        url = reverse("admin:email_center_preview", args=[obj.pk])
        return format_html('<a href="{}?lang=en">EN</a> · <a href="{}?lang=ar">AR</a>', url, url)

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        elif obj.status == CenterTemplate.APPROVED and form.changed_data:
            obj.status = CenterTemplate.DRAFT  # any edit of an approved template needs a new approval
        super().save_model(request, obj, form, change)


# ── registration ─────────────────────────────────────────────────────────────────────────────────────
_PAGES = [
    ("email-center/", home_view, "email_center_home", "Email center", "إدارة البريد والدعوات", "mark_email_read"),
    ("email-center/settings/", settings_view, "email_center_settings", "Email sending settings", "إعدادات إرسال البريد", "outgoing_mail"),
    ("email-center/contacts/", contacts_view, "email_center_contacts", "Email contacts and audiences", "جهات الاتصال والجمهور", "contacts"),
    ("email-center/ai-writer/", ai_view, "email_center_ai", "Email AI writer", "كاتب البريد بالذكاء الاصطناعي", "auto_awesome"),
    ("email-center/campaigns/", campaigns_view, "email_center_campaigns", "Email campaigns", "حملات البريد", "campaign"),
    ("email-center/invitations/", invitations_view, "email_center_invitations", "Invitations", "الدعوات", "person_add"),
]
for _route, _view, _name, _en, _ar, _icon in _PAGES:
    register_admin_view(_route, _view, name=_name, permission=PERM)
    register_page("users", title_en=_en, title_ar=_ar, icon=_icon, url_name=f"admin:{_name}", permission=PERM)
register_admin_view("email-center/preview/<int:pk>/", preview_view, name="email_center_preview", permission=PERM)
register_admin_view("email-center/campaigns/<int:pk>/", campaign_view, name="email_center_campaign", permission=PERM)

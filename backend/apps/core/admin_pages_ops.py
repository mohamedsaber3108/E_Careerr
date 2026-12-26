"""Django admin pages for the operations control plane (admin upgrade, task "ops").

Site-level pages that are not one model: permission catalogue, roles, approvals queue, staff alerts and system
health. Each page reuses the service the old console API used and never repeats its rules:

* roles / custom roles / holders / denies: apps/core/custom_role_views.py, role_views.py, admin_api_denies.py
* approvals: apps/core/approvals.py (no self-approval, permissions checked again when it runs)
* alerts: apps/core/admin_ops_views.NotificationActionView
* health: apps/core/admin_api_health.SystemHealthSummaryView

The old API views are called as plain objects with a request wrapper that carries the signed-in user, so every
rule, audit row and error text stays in one place. Sensitive writes ask for a fresh authenticator code when
two-step sign-in is on (the same step-up window the API used).
"""
from __future__ import annotations

import logging

from django import forms
from django.contrib import admin, messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from rest_framework.request import Request

from apps.core import rbac
from apps.core.admin_gates import table_probe
from apps.core.admin_upgrade import SENSITIVE_PARTS, _role_ok, register_admin_view, register_page

logger = logging.getLogger(__name__)

TEMPLATE = "admin/core/ops_page.html"


class RoleInlineMixin:
    """Inline rights follow the role codes of the model (admin_upgrade.codes_for), not Django model permissions.

    The upgrade layer only wraps the parent ModelAdmin, so an inline would vanish for staff who hold roles but no
    Django permission rows. Put this mixin in front of TabularInline or StackedInline.
    """

    def _may(self, request, manage: bool) -> bool:
        from apps.core.admin_upgrade import codes_for

        view, change = codes_for(self.model)
        return _role_ok(request, change) if manage else (_role_ok(request, view) or _role_ok(request, change))

    def has_view_permission(self, request, obj=None):
        return self._may(request, False)

    def has_add_permission(self, request, obj=None):
        return self._may(request, True)

    def has_change_permission(self, request, obj=None):
        return self._may(request, True)

    def has_delete_permission(self, request, obj=None):
        return self._may(request, True)


# ── helpers ───────────────────────────────────────────────────────────────────
def _ar() -> bool:
    return (translation.get_language() or "en").startswith("ar")


def perm_label(code: str) -> str:
    en = rbac.PERMISSIONS.get(code, code)
    ar = getattr(rbac, "PERMISSION_LABELS_AR", {}).get(code, "")
    return ar if _ar() and ar else en


def _wrap(request, body: dict | None = None) -> Request:
    """A DRF request carrying the admin user and a ready body, to call an old API view method directly."""
    req = Request(request)
    req._full_data = dict(body or {})
    req.user = request.user
    return req


def _outcome(resp) -> tuple[bool, str]:
    data = getattr(resp, "data", None) or {}
    if data.get("success"):
        return True, ""
    return False, str(data.get("message") or _("The action was refused."))


def _step_up(request, code: str) -> str | None:
    """None when allowed, else the reason. Off when two-step sign-in is off or the step-up window is open."""
    from apps.accounts import mfa

    if not mfa.mfa_required_setting():
        return None
    device = mfa.get_device(request.user)
    if device is None or not device.confirmed:
        return str(_("Set up two-step sign-in first."))
    now = timezone.now()
    if device.stepup_until and device.stepup_until > now:
        return None
    if not code:
        return str(_("Enter your authenticator code to confirm this change."))
    result = mfa.verify_code(device, code.strip(), request=request, context="step_up")
    if not result.ok:
        return str(_("The code was not accepted."))
    mfa.open_step_up(device)
    return None


def _badge(text, kind="info") -> str:
    colour = {"good": "bg-emerald-100 text-emerald-800", "warn": "bg-amber-100 text-amber-800",
              "bad": "bg-red-100 text-red-800", "info": "bg-base-100 text-base-700"}[kind]
    return format_html('<span class="inline-block rounded-default px-2 py-0.5 text-xs font-semibold {}">{}</span>',
                       colour, text)


def _status_word(status):
    """The shown word of a health status (the stored value stays English): Arabic on an Arabic screen."""
    words = {"healthy": _("Healthy"), "warning": _("Warning"), "error": _("Error"),
             "not_configured": _("Not configured")}
    return words.get(status, status)


SEVERITY_KIND = {"info": "info", "warning": "warn", "high": "bad", "critical": "bad", "medium": "warn", "low": "info"}
STATUS_KIND = {"healthy": "good", "not_configured": "info", "warning": "warn", "error": "bad", "open": "bad",
               "acknowledged": "warn", "snoozed": "info", "resolved": "good", "pending": "warn",
               "approved": "good", "rejected": "bad", "expired": "info", "executed": "good", "failed": "bad"}


def _ctx(request, title, **extra) -> dict:
    return {**admin.site.each_context(request), "title": title, "subtitle": None, **extra}


def _render(request, title, **extra):
    return TemplateResponse(request, TEMPLATE, _ctx(request, title, **extra))


def _redirect_here(request):
    return HttpResponseRedirect(request.get_full_path())


def _guard_post(request, code: str):
    """POST needs the manage code; the route itself only needs the view code."""
    if not _role_ok(request, code):
        raise PermissionDenied


def _sel(choices, empty=True):
    return ([("", "---------")] if empty else []) + list(choices)


def _widgets():
    from unfold import widgets as w

    return w


def _text(**attrs):
    return _widgets().UnfoldAdminTextInputWidget(attrs=attrs)


def _perm_choices():
    return [(c, f"{perm_label(c)} ({c})") for c in rbac.PERMISSIONS]


def _dt_widget():
    return _widgets().UnfoldAdminTextInputWidget(attrs={"type": "datetime-local"})


def _iso(value) -> str:
    if not value:
        return ""
    if timezone.is_naive(value):
        value = timezone.make_aware(value)
    return value.isoformat()


class _Form(forms.Form):
    """Base: the authenticator code field is added to the forms that change roles or decide approvals."""

    code = forms.CharField(required=False, label=_("Authenticator code"), widget=_text(autocomplete="one-time-code"),
                           help_text=_("Needed when two-step sign-in is on and you have not confirmed in the last minutes."))
    reason = forms.CharField(label=_("Reason"), max_length=300, widget=_text())


# ══ 1. Permission catalogue (01-2.1) ═══════════════════════════════════════════
def _bundles_of(code: str) -> list[str]:
    return [key for key in rbac.ROLE_BUNDLES if code in _bundle_perms(key)]


_BUNDLE_CACHE: dict = {}


def _bundle_perms(key: str):
    """Permission codes of a built-in role, the edited row when there is one. Cached for one page build."""
    if "rows" not in _BUNDLE_CACHE:
        from apps.core.models import CustomRole

        _BUNDLE_CACHE["rows"] = {r.builtin_key: r.permissions for r in CustomRole.objects.exclude(builtin_key="")}
    rows = _BUNDLE_CACHE["rows"]
    return rows.get(key, rbac.ROLE_BUNDLES[key][2]) if key != "super_admin" else rbac.ROLE_BUNDLES[key][2]


def permissions_page(request):
    _BUNDLE_CACHE.clear()
    holders_for = request.GET.get("code", "")
    holders = None
    if holders_for in rbac.PERMISSIONS and _role_ok(request, "roles.view"):
        from apps.core.custom_role_views import PermissionHoldersView

        resp = PermissionHoldersView().get(_wrap(request), holders_for)
        holders = (resp.data.get("data") or {}).get("holders", [])
    rows = []
    for code, label in rbac.PERMISSIONS.items():
        link = format_html('<a class="text-primary-600 underline" href="?code={}">{}</a>', code, _("Who has this?"))
        rows.append([
            format_html("<code>{}</code>", code), label,
            getattr(rbac, "PERMISSION_LABELS_AR", {}).get(code, ""),
            ", ".join(rbac.ROLE_BUNDLES[k][1] for k in _bundles_of(code)), link,
        ])
    table = {"headers": [_("Code"), _("Label (English)"), _("Label (Arabic)"), _("Built-in roles"), ""], "rows": rows}
    sections = [{"title": _("Permission catalogue"), "table": table}]
    if holders is not None:
        sections.insert(0, {
            "title": format_html("{}: {}", _("Who has this permission"), perm_label(holders_for)),
            "table": {"headers": [_("User"), _("Through")],
                      "rows": [[h["user_email"], ", ".join(h["via"])] for h in holders]},
            "empty": _("Nobody holds this permission."),
        })
    return _render(request, _("Permission catalogue"), sections=sections,
                   intro=_("Every action in the admin is checked against one permission code. Roles are bundles of codes."))


# ══ 2. Roles (01-2.2, 01-2.3) ══════════════════════════════════════════════════
class _ScopeFields(forms.Form):
    """Scope and amount limit of the permissions that really enforce one (rbac.SCOPABLE, rbac.THRESHOLD_CODES)."""

    sources_run_scope = forms.ChoiceField(
        label=_("Run source now: scope"), required=False, widget=_widgets().UnfoldAdminSelectWidget,
        choices=[("all", _("All sources")), ("assigned", _("Only the sources listed on the assignment"))],
        help_text=_("Applies when the role holds the permission to run a source."))
    refund_max_amount = forms.DecimalField(
        label=_("Refund limit in EGP (empty: no limit)"), required=False, min_value=1, decimal_places=2,
        widget=_widgets().UnfoldAdminTextInputWidget(attrs={"inputmode": "decimal"}),
        help_text=_("Applies when the role holds the permission to issue refunds. A larger refund needs a second approver."))
    apply_limits = forms.BooleanField(
        label=_("Save the scope and limit above (untick to keep the current ones)"), required=False, initial=False)


def _scopes_from(data: dict) -> dict:
    scopes: dict = {}
    if data.get("sources_run_scope") == "assigned":
        scopes["sources.run"] = {"scope": "assigned"}
    if data.get("refund_max_amount"):
        scopes["finance.refund"] = {"max_amount": str(data["refund_max_amount"])}
    return scopes


class CreateRoleForm(_ScopeFields, _Form):
    name = forms.CharField(label=_("Role name"), max_length=80, widget=_text())
    description = forms.CharField(label=_("Description"), required=False, max_length=300, widget=_text())
    permissions = forms.MultipleChoiceField(label=_("Permissions"), choices=[], widget=_widgets().UnfoldAdminCheckboxSelectMultiple)

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["permissions"].choices = _perm_choices()
        self.fields.pop("apply_limits", None)


class EditRoleForm(_ScopeFields, _Form):
    role = forms.ChoiceField(label=_("Role"), choices=[], widget=_widgets().UnfoldAdminSelectWidget)
    permissions = forms.MultipleChoiceField(label=_("New permission list (leave empty to keep)"), required=False,
                                            choices=[], widget=_widgets().UnfoldAdminCheckboxSelectMultiple)
    active = forms.ChoiceField(label=_("Status"), choices=[("", "---"), ("1", _("Active")), ("0", _("Switched off"))],
                               required=False, widget=_widgets().UnfoldAdminSelectWidget)

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        from apps.core.models import CustomRole

        self.fields["role"].choices = _sel((r.pk, f"{r.name} (v{r.version})") for r in CustomRole.objects.all())
        self.fields["permissions"].choices = _perm_choices()


class ResetBuiltinForm(_Form):
    role = forms.ChoiceField(label=_("Built-in role"), choices=[], widget=_widgets().UnfoldAdminSelectWidget)

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        from apps.core.models import CustomRole

        self.fields["role"].choices = _sel(
            (r.pk, f"{r.name} (v{r.version})") for r in CustomRole.objects.exclude(builtin_key=""))


def _ids_field(label):
    return forms.CharField(
        label=label, required=False, widget=forms.Textarea(attrs={"rows": 3, "class": "w-full"}),
        help_text=_("Ids (uuid) separated by spaces, commas or new lines. Empty: no limit."))


class _LimitFields(forms.Form):
    limit_sources = _ids_field(_("Limit to these sources"))
    limit_companies = _ids_field(_("Limit to these companies"))


def _limits_from(data: dict) -> dict:
    import re

    out = {}
    for kind, key in (("sources", "limit_sources"), ("companies", "limit_companies")):
        ids = [x for x in re.split(r"[\s,;]+", data.get(key) or "") if x]
        if ids:
            out[kind] = ids
    return out


class LimitsForm(_LimitFields, _Form):
    assignment = forms.ChoiceField(label=_("Assignment"), choices=[], widget=_widgets().UnfoldAdminSelectWidget)

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        from apps.core.models import AdminRoleAssignment

        self.fields["assignment"].choices = _sel(
            (a.pk, f"{a.user.email}: {a.role}") for a in AdminRoleAssignment.objects.select_related("user")[:300])


class CloneRoleForm(_Form):
    role = forms.ChoiceField(label=_("Copy from"), choices=[], widget=_widgets().UnfoldAdminSelectWidget)
    name = forms.CharField(label=_("New role name"), max_length=80, widget=_text())

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        from apps.core.models import CustomRole

        self.fields["role"].choices = _sel((r.pk, r.name) for r in CustomRole.objects.all())


class GrantRoleForm(_LimitFields, _Form):
    email = forms.EmailField(label=_("User e-mail"), widget=_widgets().UnfoldAdminEmailInputWidget)
    role = forms.ChoiceField(label=_("Role"), choices=[], widget=_widgets().UnfoldAdminSelectWidget)
    expires_at = forms.DateTimeField(label=_("Expires at (optional)"), required=False, widget=_dt_widget(),
                                     input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S"])

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        from apps.core.models import CustomRole
        from apps.core.role_views import GRANTABLE_ROLES

        built = [(k, rbac.ROLE_BUNDLES[k][1]) for k in GRANTABLE_ROLES]
        custom = [(f"{rbac.CUSTOM_PREFIX}{r.pk}", r.name) for r in CustomRole.objects.filter(active=True, builtin_key="")]
        self.fields["role"].choices = _sel(built + custom)


class RevokeRoleForm(_Form):
    assignment = forms.ChoiceField(label=_("Assignment"), choices=[], widget=_widgets().UnfoldAdminSelectWidget)

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        from apps.core.models import AdminRoleAssignment

        self.fields["assignment"].choices = _sel(
            (a.pk, f"{a.user.email}: {a.role}") for a in AdminRoleAssignment.objects.select_related("user")[:300])


class DenyForm(_Form):
    email = forms.EmailField(label=_("User e-mail"), widget=_widgets().UnfoldAdminEmailInputWidget)
    permission = forms.ChoiceField(label=_("Permission to deny"), choices=[], widget=_widgets().UnfoldAdminSelectWidget)
    expires_at = forms.DateTimeField(label=_("Expires at (optional)"), required=False, widget=_dt_widget(),
                                     input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S"])

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["permission"].choices = _sel(_perm_choices())


class RemoveDenyForm(_Form):
    deny = forms.ChoiceField(label=_("Deny rule"), choices=[], widget=_widgets().UnfoldAdminSelectWidget)

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        from apps.core.permission_denies import active_denies

        self.fields["deny"].choices = _sel(
            (d.pk, f"{d.user.email}: {d.permission}") for d in active_denies().select_related("user")[:300])


ROLE_FORMS = {
    "create": ("roles.manage", CreateRoleForm), "edit": ("roles.manage", EditRoleForm),
    "clone": ("roles.manage", CloneRoleForm), "grant": ("roles.manage", GrantRoleForm),
    "revoke": ("roles.manage", RevokeRoleForm), "reset": ("roles.manage", ResetBuiltinForm),
    "limits": ("roles.manage", LimitsForm), "deny": ("roles.manage", DenyForm),
    "undeny": ("roles.manage", RemoveDenyForm),
}


def _user_by_email(email):
    return get_user_model().objects.filter(email__iexact=email, is_active=True).first()


def _run_role_action(request, action: str, data: dict) -> tuple[bool, str]:
    from apps.core import admin_api_denies as denies
    from apps.core import custom_role_views as crv
    from apps.core import role_views as rv

    reason = data["reason"]
    if action == "create":
        resp = crv.CustomRoleListCreateView().post(_wrap(request, {
            "name": data["name"], "description": data.get("description", ""),
            "permissions": list(data["permissions"]), "scopes": _scopes_from(data), "reason": reason}))
    elif action == "edit":
        body = {"reason": reason}
        if data.get("permissions"):
            body["permissions"] = list(data["permissions"])
        if data.get("active") in ("0", "1"):
            body["active"] = data["active"] == "1"
        if data.get("apply_limits"):
            body["scopes"] = _scopes_from(data)
        resp = crv.CustomRoleDetailView().patch(_wrap(request, body), int(data["role"]))
    elif action == "reset":
        resp = crv.CustomRoleResetView().post(_wrap(request, {"reason": reason}), int(data["role"]))
    elif action == "limits":
        resp = rv.AdminRoleAssignmentDetailView().patch(
            _wrap(request, {"reason": reason, "resource_limits": _limits_from(data)}), int(data["assignment"]))
    elif action == "clone":
        resp = crv.CustomRoleCloneView().post(_wrap(request, {"name": data["name"], "reason": reason}),
                                              int(data["role"]))
    elif action == "grant":
        user = _user_by_email(data["email"])
        if user is None:
            return False, str(_("No active user with this e-mail."))
        body = {"user_id": user.pk, "role": data["role"], "reason": reason, "resource_limits": _limits_from(data)}
        if data.get("expires_at"):
            body["expires_at"] = _iso(data["expires_at"])
        resp = rv.AdminRoleAssignmentCreateView().post(_wrap(request, body))
    elif action == "revoke":
        resp = rv.AdminRoleAssignmentDetailView().delete(_wrap(request, {"reason": reason}), int(data["assignment"]))
    elif action == "deny":
        user = _user_by_email(data["email"])
        if user is None:
            return False, str(_("No active user with this e-mail."))
        body = {"user_id": user.pk, "permission": data["permission"], "reason": reason}
        if data.get("expires_at"):
            body["expires_at"] = _iso(data["expires_at"])
        resp = denies.DenyListCreateView().post(_wrap(request, body))
    else:
        resp = denies.DenyDetailView().delete(_wrap(request, {"reason": reason}), int(data["deny"]))
    return _outcome(resp)


def _deny_enabled() -> bool:
    from apps.core import permission_denies as pd
    from apps.core.flags import is_enabled

    return is_enabled(pd.FLAG, default=False)


def _scope_text(entry) -> str:
    if not entry:
        return str(_("All, no limit"))
    parts = [str(_("Assigned only")) if entry.get("scope") == "assigned" else str(_("All"))]
    if entry.get("max_amount"):
        parts.append(str(_("up to %(n)s EGP")) % {"n": entry["max_amount"]})
    return ", ".join(parts)


def roles_page(request):
    from apps.core.custom_role_views import CustomRolePreviewView, _holders
    from apps.core.models import AdminRoleAssignment, CustomRole

    can_manage = _role_ok(request, "roles.manage")
    forms_bound: dict[str, forms.Form] = {}
    if request.method == "POST":
        action = request.POST.get("action", "")
        if action not in ROLE_FORMS or (action in ("deny", "undeny") and not _deny_enabled()):
            raise PermissionDenied
        _guard_post(request, ROLE_FORMS[action][0])
        form = ROLE_FORMS[action][1](request.POST, prefix=action)
        if form.is_valid():
            problem = _step_up(request, form.cleaned_data.get("code", ""))
            if problem:
                messages.error(request, problem)
            else:
                ok, message = _run_role_action(request, action, form.cleaned_data)
                if ok:
                    messages.success(request, _("Saved."))
                    return _redirect_here(request)
                messages.error(request, message)
        forms_bound[action] = form

    now = timezone.now()
    built_rows = []
    builtin = {r.builtin_key: r for r in CustomRole.objects.exclude(builtin_key="")}
    for key, (level, label, default_perms) in rbac.ROLE_BUNDLES.items():
        n = AdminRoleAssignment.objects.filter(role=key).count()
        row = builtin.get(key)
        perms = row.permissions if row is not None else default_perms
        if row is None:
            name, version = label, format_html("{}", _("code default"))
        else:
            edited = row.version > 1 or list(row.permissions) != list(default_perms) or bool(row.scopes)
            name = format_html('<a class="text-primary-600 underline" href="?role={}">{}</a>', row.pk, label)
            edited_text = _("edited")
            version = f"v{row.version}" + (f" ({edited_text})" if edited else "")
        built_rows.append([name, level, len(perms), n, version,
                           ", ".join(perm_label(c) for c in perms[:6]) + (" ..." if len(perms) > 6 else "")])
    custom_rows = []
    for r in CustomRole.objects.filter(builtin_key=""):
        key = f"{rbac.CUSTOM_PREFIX}{r.pk}"
        custom_rows.append([
            format_html('<a class="text-primary-600 underline" href="?role={}">{}</a>', r.pk, r.name),
            f"v{r.version}", _badge(_("Active") if r.active else _("Switched off"), "good" if r.active else "info"),
            len(r.permissions), _holders(key).count(), r.updated_at.strftime("%Y-%m-%d %H:%M")])
    assign_rows = []
    for a in AdminRoleAssignment.objects.select_related("user", "granted_by")[:200]:
        expired = a.expires_at is not None and a.expires_at <= now
        assign_rows.append([
            a.user.email, a.role,
            (a.expires_at.strftime("%Y-%m-%d %H:%M") if a.expires_at else "-")
            + (" (expired)" if expired else ""),
            a.granted_by.email if a.granted_by_id else "", a.reason,
            "; ".join(f"{k}: {len(v)}" for k, v in (a.resource_limits or {}).items() if v) or "-"])
    sections = [
        {"title": _("Built-in role templates"), "table": {
            "headers": [_("Role"), _("Level"), _("Permissions"), _("Assigned"), _("Version"), _("Includes")],
            "rows": built_rows}, "intro": _("Each built-in role can be edited like a custom role. Reset puts it back to the default.")},
        {"title": _("Custom roles"), "table": {
            "headers": [_("Name"), _("Version"), _("Status"), _("Permissions"), _("Holders"), _("Updated")],
            "rows": custom_rows}, "empty": _("No custom roles yet.")},
    ]
    role_id = request.GET.get("role", "")
    if role_id.isdigit() and CustomRole.objects.filter(pk=int(role_id)).exists():
        data = CustomRolePreviewView().get(_wrap(request), int(role_id)).data["data"]
        sections.insert(2, {
            "title": format_html("{}: {} (v{})", _("What this role can do"), data["name"], data["version"]),
            "table": {"headers": [_("Code"), _("Permission"), _("Scope and limit")],
                      "rows": [[format_html("<code>{}</code>", p["code"]),
                                p["label_ar"] if _ar() and p["label_ar"] else p["label"],
                                _scope_text(data["scopes"].get(p["code"]))] for p in data["can_do"]]}})
        sections.insert(3, {
            "title": _("Who holds this role"),
            "table": {"headers": [_("User"), _("Expires")],
                      "rows": [[h["user_email"], h["expires_at"] or "-"] for h in data["holders"]]},
            "empty": _("Nobody holds this role.")})
    sections.append({"title": _("Role assignments"), "table": {
        "headers": [_("User"), _("Role"), _("Expires"), _("Given by"), _("Reason"), _("Limited to")],
        "rows": assign_rows},
        "empty": _("No assignments yet. Admin and Super Admin users hold their role without a row.")})
    if _deny_enabled():
        from apps.core.permission_denies import active_denies

        sections.append({"title": _("Permission deny rules"), "table": {
            "headers": [_("User"), _("Permission"), _("Expires"), _("Reason")],
            "rows": [[d.user.email, d.permission, d.expires_at.strftime("%Y-%m-%d %H:%M") if d.expires_at else "-",
                      d.reason] for d in active_denies().select_related("user")[:200]]},
            "empty": _("No deny rules.")})
    page_forms = []
    if can_manage:
        titles = {"create": _("Create a custom role"), "edit": _("Change a role (new version)"),
                  "clone": _("Clone a role"), "grant": _("Give a role (optionally until a date)"),
                  "revoke": _("Take a role away"), "reset": _("Reset a built-in role to its default"),
                  "limits": _("Limit a role assignment to chosen sources or companies"), "deny": _("Deny one permission to one user"),
                  "undeny": _("Remove a deny rule")}
        for key, (_code, cls) in ROLE_FORMS.items():
            if key in ("deny", "undeny") and not _deny_enabled():
                continue
            page_forms.append({"key": key, "title": titles[key], "form": forms_bound.get(key) or cls(prefix=key)})
    return _render(request, _("Roles"), sections=sections, page_forms=page_forms,
                   intro=_("Roles are made of permission codes. A role can only hold codes its creator holds."))


# ══ 3. Approvals (01-3.3) ══════════════════════════════════════════════════════
class DecideForm(forms.Form):
    approval = forms.IntegerField(widget=forms.HiddenInput)
    decision = forms.ChoiceField(choices=[("approve", "approve"), ("reject", "reject")])
    note = forms.CharField(required=False, max_length=500)
    code = forms.CharField(required=False, max_length=20)


def _affected(a) -> list[str]:
    """Short 'key: value' pairs of the request payload that name the records it touches. Secrets never shown."""
    out = []
    for key, value in (a.payload or {}).items():
        low = str(key).lower()
        if any(p in low for p in SENSITIVE_PARTS):
            continue
        if isinstance(value, (list, tuple)):
            out.append(f"{key}: {len(value)}")
        elif isinstance(value, (str, int, float, bool)) and (low.endswith(("id", "ids", "key", "slug", "count"))
                                                              or low in ("user", "target", "company", "job", "flag")):
            out.append(f"{key}: {str(value)[:60]}")
        if len(out) >= 6:
            break
    return out


_PREVIEW_LABELS = {"subject_en": _("Subject (English)"), "body_en": _("Message (English)"),
                   "subject_ar": _("Subject (Arabic)"), "body_ar": _("Message (Arabic)")}


def readable_preview(preview) -> dict | None:
    """The AI-draft preview from the approvals service as labelled fields (never the raw dict).

    Kinds the services return: fields (label -> text), text (before / after), pairs (before -> after), unavailable.
    """
    if not isinstance(preview, dict):
        return None
    kind = preview.get("kind")
    out: dict = {"kind": kind, "fields": [], "pairs": [], "before": "", "after": "", "title": ""}
    if kind == "fields":
        out["fields"] = [(_PREVIEW_LABELS.get(k, k.replace("_", " ").capitalize()), str(v))
                         for k, v in (preview.get("fields") or {}).items()]
    elif kind == "text":
        out.update(title=str(preview.get("title") or ""), before=str(preview.get("before") or ""),
                   after=str(preview.get("after") or ""),
                   fields=[(_("Language"), str(preview["language"]))] if preview.get("language") else [])
        if preview.get("model"):
            out["fields"].append((_("Model"), str(preview["model"])))
    elif kind == "pairs":
        out["pairs"] = [(str(p.get("before") or "-"), str(p.get("after") or "-")) for p in preview.get("pairs") or []]
    return out


def approvals_page(request):
    from apps.core import approvals
    from apps.core.admin_ops_views import _approval_row
    from apps.core.models import ApprovalRequest
    from django.db.models import Q

    if request.method == "POST":
        form = DecideForm(request.POST)
        if not form.is_valid():
            messages.error(request, _("The decision was not understood."))
            return _redirect_here(request)
        d = form.cleaned_data
        problem = _step_up(request, d.get("code", ""))
        if problem:
            messages.error(request, problem)
            return _redirect_here(request)
        try:
            approvals.decide(approval_id=d["approval"], approver=request.user, approve=d["decision"] == "approve",
                             note=d["note"], request=request)
            messages.success(request, _("Decision saved."))
        except approvals.AuditWriteFailed:
            messages.error(request, _("The change was not saved because the audit log could not be written. Try again."))
        except approvals.ApprovalError as exc:
            messages.error(request, str(exc))
        return _redirect_here(request)

    ApprovalRequest.objects.filter(status="pending", expires_at__lte=timezone.now()).update(status="expired")
    qs = ApprovalRequest.objects.select_related("requested_by", "decided_by")
    status_f = request.GET.get("status", "pending")
    if status_f and status_f != "all":
        qs = qs.filter(status=status_f)
    kind = request.GET.get("action", "")
    if kind:
        qs = qs.filter(action=kind[:80])
    risk = request.GET.get("risk", "")
    if risk:
        qs = qs.filter(risk=risk[:10])
    term = (request.GET.get("q") or "").strip()[:100]
    if term:
        qs = qs.filter(Q(summary__icontains=term) | Q(action__icontains=term) | Q(requested_by__email__icontains=term))
    rows = []
    for a in qs.order_by("-created_at")[:100]:
        spec = approvals.ACTIONS.get(a.action)
        row = _approval_row(a, request.user)
        rows.append({
            "obj": a, "risk_badge": _badge(a.risk, SEVERITY_KIND.get(a.risk, "info")),
            "status_badge": _badge(a.status, STATUS_KIND.get(a.status, "info")),
            "affected": _affected(a), "preview": readable_preview(row.get("preview")), "ai_draft": bool(spec and spec.ai_draft),
            "can_decide": a.status == "pending" and (a.requested_by_id != request.user.pk or (
                spec is not None and approvals.solo_block(a, spec, check_note=False) is None)),
            "own": a.requested_by_id == request.user.pk,
        })
    filters = {"status": status_f, "action": kind, "risk": risk, "q": term}
    return _render(request, _("Approvals"), approval_rows=rows, filters=filters,
                   status_choices=["pending", "approved", "rejected", "expired", "executed", "failed", "all"],
                   action_choices=sorted(approvals.ACTIONS), risk_choices=["low", "medium", "high"],
                   intro=_("Sensitive actions wait here for a second person. You cannot approve your own request."))


# ══ 4. Staff alerts (01-6.1) ═══════════════════════════════════════════════════
class NotificationActionForm(forms.Form):
    notification = forms.IntegerField(widget=forms.HiddenInput)
    action = forms.ChoiceField(choices=[("ack", "ack"), ("assign", "assign"), ("snooze", "snooze"),
                                        ("resolve", "resolve"), ("reopen", "reopen"),
                                        ("note", "note")])
    assignee_email = forms.EmailField(required=False)
    hours = forms.IntegerField(required=False, min_value=1, max_value=720)
    note = forms.CharField(required=False, max_length=500)


def notifications_page(request):
    from django.db.models import Count
    from apps.core.admin_ops_views import NotificationActionView, _wake_snoozed
    from apps.core.models import AdminNotification

    if request.method == "POST":
        form = NotificationActionForm(request.POST)
        if not form.is_valid():
            messages.error(request, _("The action was not understood."))
            return _redirect_here(request)
        d = form.cleaned_data
        body = {"action": d["action"], "note": d["note"]}
        if d["action"] == "assign":
            target = _user_by_email(d["assignee_email"] or "")
            body["user_id"] = target.pk if target else None
        if d["action"] == "snooze":
            body["hours"] = d["hours"]
        resp = NotificationActionView().post(_wrap(request, body), d["notification"])
        ok, message = _outcome(resp)
        (messages.success if ok else messages.error)(request, _("Saved.") if ok else message)
        return _redirect_here(request)

    _wake_snoozed()
    qs = AdminNotification.objects.select_related("assignee")
    status_f = request.GET.get("status", "active")
    if status_f == "active":
        qs = qs.exclude(status="resolved")
    elif status_f != "all":
        qs = qs.filter(status=status_f)
    category = request.GET.get("category", "")
    severity = request.GET.get("severity", "")
    if category:
        qs = qs.filter(category=category)
    if severity:
        qs = qs.filter(severity=severity)
    order = {"critical": 0, "high": 1, "warning": 2, "info": 3}
    notes = sorted(qs[:200], key=lambda n: (order.get(n.severity, 9), -n.last_seen.timestamp()))
    rows = [{"obj": n, "sev_badge": _badge(n.severity, SEVERITY_KIND.get(n.severity, "info")),
             "status_badge": _badge(n.status, STATUS_KIND.get(n.status, "info")),
             "category_label": n.get_category_display()} for n in notes]
    counts = {r["category"]: r["n"] for r in AdminNotification.objects.exclude(status="resolved")
              .values("category").annotate(n=Count("id"))}
    return _render(request, _("Staff alerts"), notification_rows=rows,
                   filters={"status": status_f, "category": category, "severity": severity},
                   status_choices=["active", "open", "acknowledged", "snoozed", "resolved", "all"],
                   category_choices=[(c, f"{label} ({counts.get(c, 0)})")
                                     for c, label in AdminNotification.CATEGORY_CHOICES],
                   severity_choices=[c for c, _l in AdminNotification.SEVERITY_CHOICES],
                   intro=_("Repeated alerts with the same key are counted, not listed again."))


# ══ 5. System health (09-1.2) ══════════════════════════════════════════════════
def _celery_queues() -> list[list]:
    """Workers and the queues they consume, from the Celery control channel. Empty rows when no worker answers."""
    try:
        from celery import current_app

        inspect = current_app.control.inspect(timeout=1)
        queues = inspect.active_queues() or {}
        active = inspect.active() or {}
        rows = []
        for worker, qlist in sorted(queues.items()):
            rows.append([worker, ", ".join(sorted(q.get("name", "") for q in qlist)), len(active.get(worker, []))])
        return rows
    except Exception:
        logger.warning("ops_health_celery_inspect_failed", exc_info=True)
        return []


def _scraper_rows() -> list[list]:
    from apps.core.models import PipelineHealth
    from apps.jobs.models import Source

    rows = []
    for s in Source.objects.filter(is_active=True).order_by("name")[:100]:
        bad = s.last_run_status == "failed"
        rows.append([s.name, _badge(s.last_run_status or "never", "bad" if bad else "good"),
                     s.last_run_at.strftime("%Y-%m-%d %H:%M") if s.last_run_at else "-"])
    return rows


def _resource_rows() -> list[list]:
    """CPU, memory and disk now (M19.1). Opens or closes the threshold alerts as a side effect."""
    from apps.monitoring import system_resources

    try:
        rows = system_resources.evaluate(raise_alerts=True)
    except Exception:
        logger.exception("ops_health_resources_failed")
        return []
    kind = {"ok": "good", "alert": "bad", "unknown": "info"}
    text = {"ok": _("Normal"), "alert": _("Over the limit"), "unknown": _("Not available")}
    return [[r["label"], "-" if r["value"] is None else f"{r['value']:.0f}%", f"{r['limit']:.0f}%",
             _badge(text[r["status"]], kind[r["status"]])] for r in rows]


def _stamp(value) -> str:
    return timezone.localtime(value).strftime("%Y-%m-%d %H:%M") if value else "-"


def _delivery_rows() -> list[list]:
    """Payment-webhook and email-delivery lines (M19.1): real counts of the last 24 hours, read-only."""
    from datetime import timedelta

    from django.db.models import Max

    from apps.emails.models import EmailLog
    from apps.payments.models import WebhookEvent

    since = timezone.now() - timedelta(hours=24)
    rows = []
    try:
        events = WebhookEvent.objects
        last = events.aggregate(m=Max("received_at"))["m"]
        failed = events.filter(received_at__gte=since, status=WebhookEvent.Status.FAILED).count()
        total = events.filter(received_at__gte=since).count()
        rows.append([_("Payment webhooks: last event"), _badge(_stamp(last) if last else _("No event yet"),
                                                                 "good" if last else "info"),
                     _("%(n)s events in the last 24 hours") % {"n": total}])
        rows.append([_("Payment webhooks: failed, 24 hours"), _badge(failed, "bad" if failed else "good"),
                     _("Events with status failed") if failed else _("No failed event")])
    except Exception:
        logger.exception("ops_health_webhooks_failed")
        rows.append([_("Payment webhooks"), _badge(_("Not available"), "info"), ""])
    try:
        logs = EmailLog.objects.filter(sent_at__gte=since)
        failed = logs.filter(failed=True).count()
        sent = logs.filter(failed=False).count()
        rows.append([_("Email delivery: sent, 24 hours"), _badge(sent, "good" if sent or not failed else "info"), ""])
        rows.append([_("Email delivery: failed, 24 hours"), _badge(failed, "bad" if failed else "good"),
                     _("Check the email accounts and the error text in the email log") if failed
                     else _("No failed email")])
    except Exception:
        logger.exception("ops_health_email_failed")
        rows.append([_("Email delivery"), _badge(_("Not available"), "info"), ""])
    return rows


def health_page(request):
    from apps.core.admin_api_health import SystemHealthSummaryView
    from apps.core.models import PipelineHealth

    try:
        data = SystemHealthSummaryView().get(_wrap(request)).data["data"]
    except Exception:
        logger.exception("ops_health_failed")
        data = {"overall": "error", "checks": [{"name": "Health probes", "status": "error",
                                                 "message": "The probes could not run."}],
                "synthetic": {"checks": []}, "alerts": {"open_total": None}, "beat": {}, "csp_reports": {},
                "error_tracking": {"dsn_configured": False}}
    checks = data["checks"]
    lookup = lambda *names: [c for c in checks if any(n.lower() in c["name"].lower() for n in names)]  # noqa: E731

    def table(items):
        return {"headers": [_("Check"), _("Status"), _("Details")],
                "rows": [[c["name"], _badge(_status_word(c["status"]), STATUS_KIND.get(c["status"], "info")),
                          c.get("message", "")]
                         for c in items]}

    server = lookup("Database", "Redis", "Email", "Malware")
    taken = {id(c) for c in server}
    sections = [
        {"title": _("Server, database and cache"), "table": table(server)},
        {"title": _("Celery workers and queues"), "table": {
            "headers": [_("Worker"), _("Queues"), _("Running tasks")], "rows": _celery_queues()},
         "empty": _("No Celery worker answered."), "extra": table(lookup("Celery"))},
        {"title": _("Scraper workers"), "table": {"headers": [_("Source"), _("Last status"), _("Last run")],
                                                  "rows": _scraper_rows()}, "empty": _("No active source.")},
        {"title": _("Background tasks"), "table": {
            "headers": [_("Task"), _("Last status"), _("Last run"), _("Runs")],
            "rows": [[p.task_name, _badge(p.last_status, "bad" if p.last_status == "failed" else "good"),
                      p.last_run_at.strftime("%Y-%m-%d %H:%M") if p.last_run_at else "-", p.run_count]
                     for p in PipelineHealth.objects.all()[:100]]}, "empty": _("No task has reported yet.")},
        {"title": _("Server resources (CPU, memory, disk)"), "table": {
            "headers": [_("Resource"), _("Use"), _("Alert at"), _("Status")], "rows": _resource_rows()},
         "empty": _("The server resources could not be read.")},
        {"title": _("Payment webhooks and email delivery"), "table": {
            "headers": [_("Check"), _("Status"), _("Details")], "rows": _delivery_rows()}},
        {"title": _("Certificates and backups"), "table": table(
            [c for c in checks if id(c) not in taken and not any(w in c["name"] for w in ("Celery",))])},
        {"title": _("Synthetic checks"), "table": {
            "headers": [_("Check"), _("Result"), _("Status code"), _("Latency (ms)"), _("Checked")],
            "rows": [[c["name"], _badge(_("Passed") if c["passed"] else _("Failed"), "good" if c["passed"] else "bad"),
                      c["status_code"], c["latency_ms"], c["checked_at"][:16].replace("T", " ")]
                     for c in data["synthetic"]["checks"]]}, "empty": _("No synthetic check result yet.")},
    ]
    return _render(request, _("System health"), sections=sections,
                   overall=_badge(_status_word(data["overall"]), STATUS_KIND.get(data["overall"], "info")),
                   facts=[(_("Open health and security alerts"), "-" if data["alerts"].get("open_total") is None else data["alerts"]["open_total"]),
                          (_("Error tracking configured"),
                           _("Yes") if data["error_tracking"]["dsn_configured"] else _("No"))],
                   intro=_("Read-only. The probes run now, on this page load."))


# ── registration ──────────────────────────────────────────────────────────────
# Gate (spec 01 req 1.2): none of these modules has a flag in the old registry, so each is gated by a health probe.
def _reg(route, view, name, permission, area, title_en, title_ar, icon, *models):
    gate = {"probe": table_probe(*models)}
    register_admin_view(route, view, name=name, permission=permission, **gate)
    register_page(area, title_en=title_en, title_ar=title_ar, icon=icon, url_name=f"admin:{name}",
                  permission=permission, **gate)


_reg("ops/permissions/", permissions_page, "ops_permissions", "roles.view", "settings", "Permission catalogue",
     "كتالوج الصلاحيات", "key", "core.CustomRole", "core.AdminRoleAssignment")
_reg("ops/roles/", roles_page, "ops_roles", "roles.view", "settings", "Roles", "الأدوار", "admin_panel_settings",
     "core.CustomRole", "core.AdminRoleAssignment")
_reg("ops/approvals/", approvals_page, "ops_approvals", "approvals.decide", "settings", "Approvals queue",
     "طابور الموافقات", "approval", "core.ApprovalRequest")
_reg("ops/notifications/", notifications_page, "ops_notifications", "notifications.manage", "settings",
     "Staff alerts", "تنبيهات الفريق", "notifications_active", "core.AdminNotification")
_reg("ops/health/", health_page, "ops_health", "system.health", "monitoring", "System health", "صحة النظام",
     "monitor_heart", "core.PipelineHealth")

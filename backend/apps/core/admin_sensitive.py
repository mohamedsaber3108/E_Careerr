"""Two-person approval for the sensitive admin actions of master spec 6.4 (checklist M6.4).

Each action here is requested with `admin_stepup.submit_for_approval` and decided with `admin_stepup.decide`
(apps.core.approvals underneath). The requester can never approve their own request, both people are checked
again when the action runs, and every request, decision and result has an audit row.

Spec 6.4 list and where each one stands (kept here so there is one place to read it; tests assert the registry):

| Sensitive action                              | How it is covered                                                  |
| bulk user export, sensitive downloads         | exports.py / admin_exports.py: step-up, approval above threshold   |
| full account deletion                         | accounts GDPR delete request (dual approval already)               |
| role escalation, Super Admin changes          | this module: security.grant_superuser                              |
| refund above threshold, adjustments           | payments: refund request + approver, adjustment approval           |
| payment gateway credential / payment settings | this module: payments.setting_change (PricingSetting)              |
| API key creation, rotation, revocation        | this module: ai.credential_delete (revocation). Create/rotate: step-up only |
| domain / DNS / security configuration         | not an admin screen (infrastructure), not covered                  |
| bulk content deletion, mass publishing        | this module: security.mass_delete; mass publish: content.publish   |
| scraping configuration with heavy load        | sources.backfill / sources.stop_all use step-up (no second person) |
| production-wide feature disablement           | flags: step-up, flag change by copilot needs approval              |
"""
from __future__ import annotations

from django.apps import apps
from django.contrib import admin, messages
from django.http import HttpResponseRedirect
from django.utils.translation import gettext_lazy as _

from apps.core import approvals, rbac
from apps.core.audit import record

MAX_DELETE_ROWS = 5000
# PricingSetting keys that change what customers are charged or when money moves.
PAYMENT_SETTING_KEYS = frozenset({"refund_approval", "vat", "billing_grace", "billing_reminders"})


# ── 1. Super Admin grant ─────────────────────────────────────────────────────
def _execute_grant_superuser(req) -> dict:
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.select_for_update().filter(pk=req.payload.get("user_id"), is_active=True).first()
    if user is None:
        raise LookupError("user_missing")
    user.is_superuser = True
    user.save(update_fields=["is_superuser"])
    from apps.accounts.admin_session import revoke_user_sessions

    revoke_user_sessions(user)  # the person signs in again as Super Admin
    return {"user_id": user.pk, "is_superuser": True}


def request_superuser(request, user) -> object | None:
    """Ask a second Super Admin to make `user` a Super Admin. Nobody can ask it for themselves."""
    from apps.core import admin_stepup

    if user.pk == request.user.pk:
        messages.error(request, _("You cannot make yourself a Super Admin."), fail_silently=True)
        record(request=request, actor=request.user, action="roles.grant", target=f"user:{user.pk} role:super_admin",
               result="denied", status_code=403, reason="self_escalation_blocked")
        return None
    return admin_stepup.submit_for_approval(
        request, "security.grant_superuser", {"user_id": user.pk},
        f"Make {user.email} a Super Admin. Requested in the admin")


# ── 2. Mass delete ───────────────────────────────────────────────────────────
def _execute_mass_delete(req) -> dict:
    from apps.core.admin_upgrade import codes_for, is_immutable

    label, pks = req.payload.get("model", ""), req.payload.get("pks") or []
    model = apps.get_model(label)
    if model not in admin.site._registry or is_immutable(model):
        raise PermissionError("model_not_deletable")
    if not rbac.has_admin_permission(req.requested_by, codes_for(model)[1]):
        raise PermissionError("requester_cannot_delete_model")
    deleted, per_model = model._default_manager.filter(pk__in=pks).delete()
    record(request=None, actor=req.requested_by, action="admin.mass_delete", target=label, result="allowed",
           reason=f"approved request {req.pk}", after={"rows": deleted, "by_model": per_model})
    return {"deleted": deleted}


def request_mass_delete(modeladmin, request, pks: list[str]):
    """Called from admin_stepup.guard_bulk once a delete over the row limit is confirmed. Returns a redirect."""
    from apps.core import admin_stepup

    label = modeladmin.model._meta.label
    req = None
    if len(pks) <= MAX_DELETE_ROWS:
        req = admin_stepup.submit_for_approval(
            request, "security.mass_delete", {"model": label, "pks": pks, "count": len(pks)},
            f"Delete {len(pks)} {modeladmin.model._meta.verbose_name_plural}. Requested in the admin")
    else:
        messages.error(request, _("Too many rows for one request. Select %(n)s or fewer.") % {"n": MAX_DELETE_ROWS},
                       fail_silently=True)
    return HttpResponseRedirect(request.path)


# ── 3. Payment settings ──────────────────────────────────────────────────────
def _execute_payment_setting(req) -> dict:
    from apps.payments.models import PricingSetting

    key = req.payload.get("key")
    if key not in PAYMENT_SETTING_KEYS:
        raise ValueError("not_a_payment_setting")
    PricingSetting.objects.update_or_create(
        key=key, defaults={"value_json": req.payload.get("value") or {}, "updated_by": req.requested_by})
    return {"key": key}


def request_payment_setting(request, key: str, value: dict):
    from apps.core import admin_stepup

    return admin_stepup.submit_for_approval(
        request, "payments.setting_change", {"key": key, "value": value},
        f"Change payment setting {key}. Requested in the admin")


# ── 4. AI key deletion ───────────────────────────────────────────────────────
def _execute_ai_credential_delete(req) -> dict:
    from apps.intelligence.models import AIProviderCredential

    cred = AIProviderCredential.objects.select_for_update().filter(pk=req.payload.get("cred_id")).first()
    if cred is None:
        raise LookupError("credential_missing")
    if cred.routes.exists():
        raise ValueError("credential_in_use")
    info = {"provider": cred.provider, "label": cred.label, "key_last4": cred.key_last4}
    cred.delete()
    record(request=None, actor=req.requested_by, action="ai.credential.delete", target=f"ai-credential:{req.payload.get('cred_id')}",
           result="allowed", reason=f"approved request {req.pk}", before=info)
    return {"deleted": info["label"]}


def request_ai_credential_delete(request, cred, reason: str):
    """The approval request, or None when the user may not ask. Used by the admin page and the old API view."""
    try:
        return approvals.create_request(
            user=request.user, action="ai.credential_delete",
            payload={"cred_id": cred.pk, "provider": cred.provider, "reason": reason[:300]},
            summary=f"Delete AI credential {cred.provider} / {cred.label} (key ending {cred.key_last4}). "
                    f"Reason: {reason[:120]}", request=request)
    except approvals.ApprovalError:
        return None


approvals.register(approvals.ApprovalAction(
    key="security.grant_superuser", request_permission="roles.manage", approve_permission="roles.manage",
    execute=_execute_grant_superuser, risk="high"))
approvals.register(approvals.ApprovalAction(
    key="security.mass_delete", request_permission="django_admin.access", approve_permission="approvals.decide",
    execute=_execute_mass_delete, risk="high"))
approvals.register(approvals.ApprovalAction(
    key="payments.setting_change", request_permission="pricing.manage", approve_permission="pricing.manage",
    execute=_execute_payment_setting, risk="high"))
approvals.register(approvals.ApprovalAction(
    key="ai.credential_delete", request_permission="ai.config", approve_permission="ai.config",
    execute=_execute_ai_credential_delete, risk="high"))

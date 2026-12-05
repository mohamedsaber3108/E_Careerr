"""
Admin API for Rashid's dynamic rules (spec 05 task 3). Permission `ai.manage`, every change audited.

GET   /rashid/admin/rules/              all rules + the fields a condition may use
POST  /rashid/admin/rules/              {name, instruction, condition?, priority?, audience?, language?, reason}
PATCH /rashid/admin/rules/<id>/         any of the above + is_active, reason
POST  /rashid/admin/rules/test/         {message, language?, role?, state?: {user: {...}}} -> the rules that would apply
"""
from __future__ import annotations

from django.db import IntegrityError, transaction
from rest_framework.views import APIView

from apps.core import rbac
from apps.core.role_views import _audit_down, _audited, _AuditWriteFailed, _fail, _ok
from apps.rashid.admin_views import _body, _need_reason
from apps.rashid.brain import composer, rules
from apps.rashid.models import RashidRule

PERM = [rbac.HasAdminPermission("ai.manage")]
AUDIENCES = {a for a, _ in RashidRule.AUDIENCES}
LANGS = {a for a, _ in RashidRule.LANGUAGES}


def _row(r: RashidRule) -> dict:
    return {"id": r.pk, "name": r.name, "instruction": r.instruction, "condition": r.condition or {},
            "priority": r.priority, "audience": r.audience, "language": r.language, "is_active": r.is_active,
            "updated_at": r.updated_at.isoformat()}


def _fields(body, partial=False):
    out: dict = {}
    for key, limit in (("name", 120), ("instruction", 2000)):
        if key in body or not partial:
            v = str(body.get(key) or "").strip()
            if not v:
                return None, _fail(f"{key} is required.", f"{key}_required", 400, key)
            out[key] = v[:limit]
    if "condition" in body or not partial:
        cond = body.get("condition") or {}
        if (msg := rules.validate_condition(cond)):
            return None, _fail(msg, "bad_condition", 400, "condition")
        out["condition"] = cond
    if "priority" in body:
        try:
            out["priority"] = max(-1000, min(1000, int(body["priority"])))
        except (TypeError, ValueError):
            return None, _fail("priority must be a whole number.", "bad_priority", 400, "priority")
    if "audience" in body:
        if body["audience"] not in AUDIENCES:
            return None, _fail("Unknown audience.", "bad_audience", 400, "audience")
        out["audience"] = body["audience"]
    if "language" in body:
        if body["language"] not in LANGS:
            return None, _fail("Unknown language.", "bad_language", 400, "language")
        out["language"] = body["language"]
    if "is_active" in body:
        if not isinstance(body["is_active"], bool):
            return None, _fail("is_active must be true or false.", "bad_value", 400, "is_active")
        out["is_active"] = body["is_active"]
    return out, None


class RulesListView(APIView):
    permission_classes = PERM

    def get(self, request):
        return _ok({"rules": [_row(r) for r in RashidRule.objects.all()],
                    "fields": sorted(rules.STATE_FIELDS),
                    "audiences": sorted(AUDIENCES), "languages": sorted(LANGS)})

    def post(self, request):
        body = _body(request)
        if (e := _need_reason(body)):
            return e
        fields, err = _fields(body)
        if err:
            return err
        try:
            with transaction.atomic():
                rule = RashidRule.objects.create(created_by=request.user, updated_by=request.user, **fields)
                _audited(request=request, action="rashid.rule.create", target=f"rashid-rule:{rule.pk}",
                         result="allowed", status_code=201, reason=str(body["reason"])[:500], before={},
                         after={"name": rule.name, "is_active": rule.is_active})
        except IntegrityError:
            return _fail("A rule with this name exists.", "name_taken", 400, "name")
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_row(rule), 201)


class RuleDetailView(APIView):
    permission_classes = PERM

    def patch(self, request, rule_id):
        body = _body(request)
        if (e := _need_reason(body)):
            return e
        rule = RashidRule.objects.filter(pk=rule_id).first()
        if rule is None:
            return _fail("Not found.", "not_found", 404)
        fields, err = _fields(body, partial=True)
        if err:
            return err
        before = _row(rule)
        try:
            with transaction.atomic():
                for k, v in fields.items():
                    setattr(rule, k, v)
                rule.updated_by = request.user
                rule.save()
                _audited(request=request, action="rashid.rule.update", target=f"rashid-rule:{rule.pk}",
                         result="allowed", status_code=200, reason=str(body["reason"])[:500],
                         before={k: before[k] for k in fields if k in before}, after=fields)
        except IntegrityError:
            return _fail("A rule with this name exists.", "name_taken", 400, "name")
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_row(rule))


class RulesTestView(APIView):
    """Preview: which rules would apply to a made-up user and message. Reads nothing about real users."""
    permission_classes = PERM

    def post(self, request):
        body = _body(request)
        message = str(body.get("message") or "")
        language = body.get("language") or composer.language_of(message)
        if language not in ("ar", "en"):
            return _fail("language must be ar or en.", "bad_language", 400, "language")
        state = rules.build_state(None, message, language, str(body.get("mode") or "general"))
        extra = body.get("state") if isinstance(body.get("state"), dict) else {}
        for group in ("user", "conversation"):
            if isinstance(extra.get(group), dict):
                state[group].update({k: v for k, v in extra[group].items()
                                     if f"{group}.{k}" in rules.STATE_FIELDS})
        if body.get("role"):
            state["user"]["role"] = str(body["role"])
        chosen = rules.select(state, audience=state["user"]["role"], language=language)
        return _ok({"state": state, "applied": [_row(r) for r in chosen], "prompt_block": rules.rules_block(chosen)})

"""P01: server-side saved views, one list per staff user per console module.

A saved view is a named set of filter params (the same params the module sends to its list endpoint).
Behind the switch `admin_saved_views` (default OFF). Rows are private to their owner.
"""
from __future__ import annotations

import json
import re

from django.conf import settings
from django.db import models

from apps.core.models import UUIDModel

FLAG = "admin_saved_views"
MAX_PER_MODULE = 30
MAX_PARAMS_BYTES = 4 * 1024
MODULE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")


class SavedView(UUIDModel):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    module = models.CharField(max_length=40)
    name = models.CharField(max_length=80)
    params = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "core_saved_view"
        ordering = ["name", "id"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "module", "name"], name="uniq_saved_view_owner_module_name"),
        ]

    def __str__(self):
        return f"{self.module}/{self.name}"


class ViewError(Exception):
    def __init__(self, message: str, code: str, field: str | None = None):
        super().__init__(message)
        self.message, self.code, self.field = message, code, field


def clean_module(value) -> str:
    v = str(value or "").strip().lower()
    if not MODULE.match(v):
        raise ViewError("Use a module id such as companies or jobs.", "validation_error", "module")
    return v


def clean_name(value) -> str:
    v = " ".join(str(value or "").split())
    if not 1 <= len(v) <= 80:
        raise ViewError("Give the view a name of 1 to 80 characters.", "validation_error", "name")
    return v


def clean_params(value) -> dict:
    """Flat map of short strings, numbers and booleans only: it is replayed as query params."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ViewError("Params must be an object.", "validation_error", "params")
    out = {}
    for k, v in value.items():
        if not isinstance(k, str) or not re.match(r"^[A-Za-z0-9_.-]{1,40}$", k):
            raise ViewError("Param names use letters, digits, _ . - only.", "validation_error", "params")
        if isinstance(v, (bool, int, float)) or v is None:
            out[k] = v
        elif isinstance(v, str) and len(v) <= 200:
            out[k] = v
        else:
            raise ViewError("Param values must be short text, numbers or true/false.", "validation_error", "params")
    if len(json.dumps(out)) > MAX_PARAMS_BYTES:
        raise ViewError("The saved filters are too large.", "validation_error", "params")
    return out


def row(v: SavedView) -> dict:
    return {"uuid": str(v.uuid), "module": v.module, "name": v.name, "params": v.params,
            "updated_at": v.updated_at}

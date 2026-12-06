"""P01: internal redirects an admin manages, with the same link safety as the CMS.

Behind the switch `redirects_manager` (default OFF). A redirect maps a site path (source) to a safe link
(target). Chains and loops are refused when a row is saved.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from django.conf import settings
from django.db import models

from apps.core.cms import validate_link
from apps.core.models import UUIDModel

FLAG = "redirects_manager"
STATUS_CHOICES = [(301, "Permanent"), (302, "Temporary")]
SOURCE = re.compile(r"^/[A-Za-z0-9/_\-.%]{0,198}$")
RESERVED_PREFIXES = ("/api", "/admin-api", "/admin")


class Redirect(UUIDModel):
    source = models.CharField(max_length=200, unique=True)
    target = models.CharField(max_length=500)
    status_code = models.PositiveSmallIntegerField(default=301)
    is_active = models.BooleanField(default=True, db_index=True)
    note = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")

    class Meta:
        db_table = "core_redirect"
        ordering = ["source"]

    def __str__(self):
        return f"{self.source} -> {self.target}"


class RedirectError(Exception):
    def __init__(self, message: str, code: str, field: str | None = None):
        super().__init__(message)
        self.message, self.code, self.field = message, code, field


def _site_path(link: str) -> str | None:
    """The path part when the link stays on this site (starts with a single slash), else None."""
    if link.startswith("/") and not link.startswith("//"):
        return urlsplit(link).path or "/"
    return None


def clean_source(value) -> str:
    v = str(value or "").strip()
    if not SOURCE.match(v) or "//" in v or ".." in v:
        raise RedirectError("Use a site path that starts with a single slash, for example /old-page.",
                            "validation_error", "source")
    if v.lower().startswith(RESERVED_PREFIXES):
        raise RedirectError("Paths under /api and /admin cannot be redirected.", "validation_error", "source")
    return v.rstrip("/") or "/"


def clean_target(value) -> str:
    v = str(value or "").strip()
    if not v or len(v) > 500:
        raise RedirectError("Give a target link of up to 500 characters.", "validation_error", "target")
    reason = validate_link(v)
    if reason:
        raise RedirectError(reason, "unsafe_link", "target")
    if _site_path(v) is None:
        raise RedirectError("A redirect target must be a page on this site, for example /jobs.",
                            "validation_error", "target")
    return v


def clean_status(value) -> int:
    try:
        code = int(value if value is not None else 301)
    except (TypeError, ValueError):
        code = 0
    if code not in (301, 302):
        raise RedirectError("Status must be 301 or 302.", "validation_error", "status_code")
    return code


def check_no_loop(source: str, target: str, exclude_id: int | None = None) -> None:
    """Refuse a row that points at itself or closes a chain of active redirects."""
    seen, current = {source}, _site_path(target)
    rows = Redirect.objects.filter(is_active=True)
    if exclude_id:
        rows = rows.exclude(pk=exclude_id)
    mapping = {r.source: _site_path(r.target) for r in rows}
    for _ in range(20):
        if current is None:
            return
        current = current.rstrip("/") or "/"
        if current in seen:
            raise RedirectError("This redirect would loop back to itself.", "redirect_loop", "target")
        seen.add(current)
        current = mapping.get(current)

"""Spec 04 task 5: CMS rules in one place (link safety, versions, publish, live lookup).

Views call these functions; AI features call `create_ai_draft`, which can only ever make a draft that a
human must approve before it can go live.
"""
from __future__ import annotations

import json
import re
from urllib.parse import parse_qsl, urlsplit

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.core.models_cms import CmsBlock, CmsVersion

FLAG = "cms_console"
MAX_CONTENT_BYTES = 64 * 1024
LOCALES = ("en", "ar")
SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{0,59}$")
LINK_KEYS = {"url", "href", "link", "src", "to", "cta_url", "image_url"}
REDIRECT_PARAMS = {"redirect", "redirect_to", "redirect_uri", "next", "return", "return_to", "returnurl", "url", "continue", "goto"}
SAFE_SCHEMES = {"http", "https", "mailto", "tel"}
_CONTROL = re.compile(r"[\x00-\x20\x7f-\x9f]")


class CmsError(Exception):
    def __init__(self, message: str, code: str, field: str | None = None):
        super().__init__(message)
        self.message, self.code, self.field = message, code, field


def validate_link(value: str) -> str:
    """Return '' when the link is safe, else the reason. Allows site paths, http(s), mailto and tel."""
    raw = str(value)
    v = _CONTROL.sub("", raw)  # browsers drop tabs and newlines inside a scheme
    if not v:
        return ""
    if "\\" in v:
        return "Backslashes are not allowed in links."
    low = v.lower()
    if v.startswith("//"):
        return "Protocol-relative links are not allowed."
    if v.startswith("#"):
        return ""
    parts = urlsplit(v)
    if parts.scheme:
        if parts.scheme.lower() not in SAFE_SCHEMES:
            return "Only http, https, mailto and tel links are allowed."
        if parts.scheme.lower() in ("http", "https") and not parts.netloc:
            return "The link has no host."
    elif ":" in v.split("/", 1)[0]:
        return "Only http, https, mailto and tel links are allowed."
    for name, val in parse_qsl(parts.query, keep_blank_values=True):
        if name.lower() in REDIRECT_PARAMS:
            inner = _CONTROL.sub("", val).lower()
            if inner.startswith(("//", "http:", "https:", "javascript:", "data:", "vbscript:", "\\")) or "\\" in inner:
                return "A link may not carry an address to redirect to."
    if low.startswith(("javascript:", "data:", "vbscript:")):
        return "Script links are not allowed."
    return ""


def _walk(node, path=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _walk(v, f"{path}.{k}" if path else str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk(v, f"{path}[{i}]")
    else:
        yield path, node


def validate_content(content, locale: str) -> dict:
    """Content is a JSON object, at most 64 KB, and every link in it is safe."""
    field = f"content_{locale}"
    if not isinstance(content, dict):
        raise CmsError("Content must be an object.", "validation_error", field)
    if len(json.dumps(content, ensure_ascii=False)) > MAX_CONTENT_BYTES:
        raise CmsError("Content is too large.", "content_too_large", field)
    for path, value in _walk(content):
        if not isinstance(value, str):
            continue
        leaf = re.split(r"[.\[]", path)[-1].rstrip("]").lower()
        is_link_key = leaf in LINK_KEYS or leaf.endswith(("_url", "_href", "_link"))
        text = _CONTROL.sub("", value).lower()
        if text.startswith(("javascript:", "vbscript:", "data:text/html")) or (is_link_key and validate_link(value)):
            reason = validate_link(value) or "Script links are not allowed."
            raise CmsError(f"{path}: {reason}", "unsafe_link", field)
    return content


def validate_slug(value: str, name: str) -> str:
    v = str(value or "").strip().lower()
    if not SLUG.match(v):
        raise CmsError("Use lowercase letters, digits, - and _ (up to 60 characters).", "validation_error", name)
    return v


def _next_number(block: CmsBlock) -> int:
    return (block.versions.aggregate(m=Max("number"))["m"] or 0) + 1


def add_version(block: CmsBlock, *, user, content_en, content_ar, note: str = "", ai_generated: bool = False,
                publish_at=None) -> CmsVersion:
    content_en = validate_content(content_en or {}, "en")
    content_ar = validate_content(content_ar or {}, "ar")
    if not content_en and not content_ar:
        raise CmsError("Add content in at least one language.", "validation_error", "content_en")
    return CmsVersion.objects.create(
        block=block, number=_next_number(block), content_en=content_en, content_ar=content_ar,
        note=(note or "")[:300], ai_generated=ai_generated, created_by=user, publish_at=publish_at,
    )


def create_ai_draft(block: CmsBlock, *, content_en, content_ar, note: str = "") -> CmsVersion:
    """For AI features (through the intelligence gateway). Always a draft; a human must approve it."""
    return add_version(block, user=None, content_en=content_en, content_ar=content_ar, note=note, ai_generated=True)


def submit_for_review(version: CmsVersion, user) -> CmsVersion:
    """Author sends a draft (or a rejected version, after fixing it) to a reviewer."""
    if version.status not in (CmsVersion.DRAFT, CmsVersion.REJECTED):
        raise CmsError("Only a draft or a rejected version can be sent for review.", "bad_state")
    version.status = CmsVersion.IN_REVIEW
    version.reject_reason, version.rejected_by, version.rejected_at = "", None, None
    version.save(update_fields=["status", "reject_reason", "rejected_by", "rejected_at"])
    return version


def reject(version: CmsVersion, user, reason: str) -> CmsVersion:
    """Reviewer sends a version back to its author. A reason is required and is shown to the author."""
    reason = (reason or "").strip()
    if version.status != CmsVersion.IN_REVIEW:
        raise CmsError("Only a version in review can be rejected.", "bad_state")
    if not reason:
        raise CmsError("Give a reason so the author knows what to change.", "validation_error", "reason")
    version.status = CmsVersion.REJECTED
    version.reject_reason, version.rejected_by, version.rejected_at = reason[:500], user, timezone.now()
    version.save(update_fields=["status", "reject_reason", "rejected_by", "rejected_at"])
    return version


def archive(version: CmsVersion, user) -> CmsVersion:
    """Take a version out of use. An archived version is never live. restore_archived() brings it back."""
    if version.status == CmsVersion.ARCHIVED:
        raise CmsError("This version is already archived.", "bad_state")
    version.archived_from = version.status
    version.status = CmsVersion.ARCHIVED
    version.save(update_fields=["status", "archived_from"])
    return version


def restore_archived(version: CmsVersion, user) -> CmsVersion:
    """Back to the state it had before archiving (a published version goes live again at its old time)."""
    if version.status != CmsVersion.ARCHIVED:
        raise CmsError("Only an archived version can be restored.", "bad_state")
    back = version.archived_from if version.archived_from in dict(CmsVersion.STATUS_CHOICES) else CmsVersion.DRAFT
    if back == CmsVersion.ARCHIVED:
        back = CmsVersion.DRAFT
    version.status, version.archived_from = back, ""
    version.save(update_fields=["status", "archived_from"])
    return version


def approve(version: CmsVersion, user) -> CmsVersion:
    if version.status not in (CmsVersion.DRAFT, CmsVersion.IN_REVIEW):
        raise CmsError("Only a draft or a version in review can be approved.", "bad_state")
    version.status = CmsVersion.APPROVED
    version.approved_by, version.approved_at = user, timezone.now()
    version.save(update_fields=["status", "approved_by", "approved_at"])
    return version


def publish(version: CmsVersion, user, publish_at=None) -> CmsVersion:
    """Human drafts may be published by a publisher directly. AI drafts must be approved first."""
    if version.status == CmsVersion.PUBLISHED:
        raise CmsError("This version is already published. Use rollback to restore it.", "bad_state")
    if version.status in (CmsVersion.ARCHIVED, CmsVersion.REJECTED):
        raise CmsError("An archived or rejected version cannot be published. Restore or resubmit it first.", "bad_state")
    if version.ai_generated and version.status != CmsVersion.APPROVED:
        raise CmsError("AI-created content must be approved by a person before it is published.", "needs_approval")
    for loc in ("en", "ar"):
        if not getattr(version, f"content_{loc}", None):
            raise CmsError(
                f"Both English and Arabic content are required before publishing (missing {loc.upper()}).",
                "missing_translation", f"content_{loc}",
            )
    validate_content(version.content_en, "en")
    validate_content(version.content_ar, "ar")
    now = timezone.now()
    if version.approved_by_id is None:
        version.approved_by, version.approved_at = user, now
    version.status = CmsVersion.PUBLISHED
    version.published_by, version.published_at = user, now
    version.publish_at = publish_at or now
    version.save(update_fields=["status", "approved_by", "approved_at", "published_by", "published_at", "publish_at"])
    return version


@transaction.atomic
def rollback(block: CmsBlock, number: int, user) -> CmsVersion:
    """Restore an older published version by publishing a copy of it as a new version."""
    old = block.versions.filter(number=number, status=CmsVersion.PUBLISHED).first()
    if old is None:
        raise CmsError("Only a version that was published can be restored.", "not_found")
    now = timezone.now()
    return CmsVersion.objects.create(
        block=block, number=_next_number(block), status=CmsVersion.PUBLISHED, content_en=old.content_en,
        content_ar=old.content_ar, note=f"Rollback to v{old.number}", created_by=user, approved_by=user,
        approved_at=now, published_by=user, published_at=now, publish_at=now,
    )


def live_version(block: CmsBlock, at=None):
    at = at or timezone.now()
    return (block.versions.filter(status=CmsVersion.PUBLISHED, publish_at__lte=at)
            .order_by("-publish_at", "-number").first())


def public_blocks(page: str, locale: str) -> dict:
    """{key: content} of the live version of each block on a page, in one language (blocks with none are left out)."""
    out = {}
    for block in CmsBlock.objects.filter(page=page):
        v = live_version(block)
        content = getattr(v, f"content_{locale}", None) if v else None
        if content:
            out[block.key] = content
    return out

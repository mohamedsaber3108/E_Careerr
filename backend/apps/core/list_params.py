"""P01: page, page_size and ordering for admin list endpoints that are not DRF generic views.

Same parameter names and limits as apps.core.pagination.StandardPagination (page, page_size up to 100).
`ordering` accepts only names from an allowlist (a leading "-" reverses); anything else is a 400, never a
free-form order_by on user input.
"""
from __future__ import annotations

from math import ceil

DEFAULT_PAGE_SIZE = 25
MAX_PAGE_SIZE = 100


class ListParamError(Exception):
    def __init__(self, message: str, field: str):
        super().__init__(message)
        self.message, self.field = message, field


def _int(raw, name: str, default: int) -> int:
    if raw in (None, ""):
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ListParamError(f"{name} must be a whole number.", name)
    if value < 1:
        raise ListParamError(f"{name} must be 1 or more.", name)
    return value


def apply_list_params(request, qs, *, orderings: dict[str, str | tuple], default: str):
    """Return (rows, meta). `orderings` maps a public name to an order_by field (or tuple of fields)."""
    q = request.query_params
    page = _int(q.get("page"), "page", 1)
    size = min(_int(q.get("page_size"), "page_size", DEFAULT_PAGE_SIZE), MAX_PAGE_SIZE)
    raw = (q.get("ordering") or default).strip()
    desc = raw.startswith("-")
    name = raw[1:] if desc else raw
    if name not in orderings:
        raise ListParamError("ordering must be one of: " + ", ".join(sorted(orderings)), "ordering")
    fields = orderings[name]
    fields = (fields,) if isinstance(fields, str) else tuple(fields)
    fields = tuple(("-" + f.lstrip("-")) if desc != f.startswith("-") else f.lstrip("-") for f in fields)
    qs = qs.order_by(*fields, "pk")
    total = qs.count()
    pages = max(1, ceil(total / size))
    page = min(page, pages)
    rows = list(qs[(page - 1) * size: page * size])
    return rows, {"count": total, "page": page, "page_size": size, "total_pages": pages, "ordering": raw}

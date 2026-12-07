from django.conf import settings
from rest_framework.exceptions import NotFound
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

MAX_PAGE_SIZE = 100
# A deep offset makes the database count and skip every earlier row. Page * page_size above this answers 404
# ("Invalid page"); narrow the filters or use search instead. Setting: PAGINATION_MAX_OFFSET.
DEFAULT_MAX_OFFSET = 10_000


def clamp_int(value, default: int, low: int = 1, high: int = MAX_PAGE_SIZE) -> int:
    """`value` as an int between low and high. Missing or unreadable input gives `default`; too big or too small
    is clamped, never an error and never a 500."""
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def clamp_float(value, default, low: float = 0.0, high: float = 1.0):
    """`value` as a float between low and high, or `default` (which may be None) when it is missing or unreadable."""
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return default
    if number != number:  # NaN
        return default
    return max(low, min(high, number))


def page_args(request, default_size: int = 20, max_size: int = MAX_PAGE_SIZE) -> tuple[int, int]:
    """(page, page_size) from ?page and ?page_size for views that page by hand."""
    raw = request.query_params.get("page_size")
    size = clamp_int(raw, default_size, 1, max_size)
    if clamp_int(raw, 1, -(10 ** 9), 10 ** 9) < 1:
        size = default_size  # zero or negative: unreadable, use the default (DRF does the same)
    max_page = max(1, int(getattr(settings, "PAGINATION_MAX_OFFSET", DEFAULT_MAX_OFFSET)) // size)
    return clamp_int(request.query_params.get("page"), 1, 1, max_page), size


class StandardPagination(PageNumberPagination):
    """
    Standard pagination: page + page_size query params.
    Returns envelope with count, next, previous, and results.
    """

    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = MAX_PAGE_SIZE
    page_query_param = "page"

    def paginate_queryset(self, queryset, request, view=None):
        size = self.get_page_size(request) or self.page_size
        limit = int(getattr(settings, "PAGINATION_MAX_OFFSET", DEFAULT_MAX_OFFSET))
        raw = request.query_params.get(self.page_query_param, "1")
        if str(raw).isdigit() and int(raw) * size > max(limit, size):
            raise NotFound("Invalid page.")
        return super().paginate_queryset(queryset, request, view)

    def get_paginated_response(self, data):
        return Response(
            {
                "success": True,
                "data": {
                    "count": self.page.paginator.count,
                    "total_pages": self.page.paginator.num_pages,
                    "current_page": self.page.number,
                    "next": self.get_next_link(),
                    "previous": self.get_previous_link(),
                    "results": data,
                },
                "message": "",
                "errors": None,
            }
        )

    def get_paginated_response_schema(self, schema):
        return {
            "type": "object",
            "properties": {
                "success": {"type": "boolean"},
                "data": {
                    "type": "object",
                    "properties": {
                        "count": {"type": "integer"},
                        "total_pages": {"type": "integer"},
                        "current_page": {"type": "integer"},
                        "next": {"type": "string", "nullable": True},
                        "previous": {"type": "string", "nullable": True},
                        "results": schema,
                    },
                },
                "message": {"type": "string"},
                "errors": {"nullable": True},
            },
        }

"""Safe ordering for list endpoints (AUDIT 12.8).

DRF's OrderingFilter, with no `ordering_fields` on the view, accepts every field of the serializer, which
lets a caller sort by (and so probe) fields they should not see. This version allows client ordering only on
the fields a view lists in `ordering_fields`, and never on a private-looking name even when listed.
"""
import re

from rest_framework.filters import OrderingFilter

PRIVATE = re.compile(r"(email|phone|password|secret|token|hash|salt|api_key|ip_address|address|ssn|national)", re.I)


class SafeOrderingFilter(OrderingFilter):
    def get_valid_fields(self, queryset, view, context=None):
        if getattr(view, "ordering_fields", None) is None:
            return []  # no allowlist on the view: the view's own default ordering only
        fields = super().get_valid_fields(queryset, view, context or {})
        return [(name, label) for name, label in fields if not PRIVATE.search(name)]

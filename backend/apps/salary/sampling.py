"""Sample-size floor for salary figures [FT-14].

A market rate built from too few postings is noise. Below the floor the API says
"insufficient data" and shows no percentiles and no verdict, so nobody reads a
one-posting number as the market.
"""

from django.conf import settings
from django.db.models import Case, IntegerField, Q, Value, When

# Same floor as the job page salary estimate (apps/jobs/job_page_facts.py), so one number rules both.
DEFAULT_MIN_SAMPLE_SIZE = 3

# Egypt first (owner direction: Egypt data first). Matched on the free-text location.
EGYPT_TERMS = ("egypt", "مصر", "cairo", "القاهرة", "alexandria", "الإسكندرية", "giza", "الجيزة")


def min_sample_size() -> int:
    try:
        value = int(getattr(settings, "SALARY_MIN_SAMPLE_SIZE", DEFAULT_MIN_SAMPLE_SIZE))
    except (TypeError, ValueError):
        return DEFAULT_MIN_SAMPLE_SIZE
    return max(1, value)


def has_enough_data(rate) -> bool:
    return (rate.sample_size or 0) >= min_sample_size()


def egypt_first(queryset):
    q = Q()
    for term in EGYPT_TERMS:
        q |= Q(location__icontains=term)
    return queryset.annotate(
        _egypt_rank=Case(When(q, then=Value(0)), default=Value(1), output_field=IntegerField())
    ).order_by("_egypt_rank", "-sample_size", "role")
